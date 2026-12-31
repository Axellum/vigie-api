"""Multi-provider orchestrator: geofencing, SQLite persistence, weather fallback and simulator.

Main responsibilities:

1. Collect the seismic, volcanic and disaster feeds in parallel (USGS, EMSC, GDACS, NOAA NWS,
   USGS Volcano, the NHC and JTWC storms, the tsunami warning centres) and merge duplicates with ``deduplicate_hazards``.
2. Keep the weather available at any GPS position with an automatic switch:
   Open-Meteo (``minutely_15``) -> MET Norway Locationforecast 2.0 -> the last cached Open-Meteo
   value. When all three fail the position has **no weather** (``None``): nothing is invented.
   The weather is completed by the RainViewer radar, Open-Meteo Flood (GloFAS) and Open-Meteo
   Air Quality.
3. Persist the watchlist (``/v1/zones``), the hazard history (``/v1/history``) and the last
   valid snapshot in SQLite (``SQLiteWALStorage``).
4. Enrich every hazard with geodesic values (``distance_to_zone_km``, ``bearing_deg``,
   ``bearing_cardinal``, ``tsunami_eta_minutes``).
5. Produce the standard representations (IETF RFC 7946 GeoJSON, OASIS CAP 1.2) and the
   embedded frame (``GET /v1/embedded/frame``) protected by a CRC32.
"""

from __future__ import annotations

import asyncio
import logging
import math
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Awaitable, Literal, Optional, TypeVar

from pydantic_core import to_json

from app import __version__, clock, freshness
from app.attribution import (
    DROUGHT,
    MET_NORWAY_WEATHER,
    OPEN_METEO_WEATHER,
    RADAR,
    RAIN_PIAF,
    RAIN_RADAR_HALF_HOUR,
    SIMULATED_ID_PREFIX,
    SIMULATION_CREDIT,
    compact_credit,
    credit_text,
    fires_disclaimer_for,
    merge_credits,
    merge_disclaimers,
)
from app.callers import for_everyone
from app.collectors import sea_level_registry, station_registry
from app.collectors.arome_open_data import AromePackages, SecondWay, second_way_on
from app.collectors.asnr_nuclear import AsnrNuclearNoticesCollector
from app.collectors.atmo_pollen import AtmoPollenCollector
from app.collectors.aurora import (
    SWPCAlertsCollector,
    SWPCKpForecastCollector,
    SWPCOvationCollector,
    SWPCSolarWindCollector,
)
from app.collectors.avalanches import (
    SOURCE_LINKS,
    EuregioAvalancheCollector,
    SLFAvalancheCollector,
    is_bulletin_active,
    refresh_expiry_flags,
    regions_touching_cell,
    resolve_avalanche_coverage,
    summarize_point_avalanche,
)
from app.collectors.base import BaseCollector, CollectorUnavailableError, Fetched, reading_ahead
from app.collectors.budget import share_budgets
from app.collectors.candhis import CandhisCollector, candhis_key_from_env
from app.collectors.coops_tides import CoopsTidesCollector
from app.collectors.day_extremes import with_day_extremes
from app.collectors.day_winds import with_day_winds
from app.collectors.disasters import GDACSCollector, NOAANWSCollector
from app.collectors.dry_code import with_dry_days
from app.collectors.dwd import DWDCollector
from app.collectors.eccc import ECCCCollector
from app.collectors.eclipse_clouds import EclipseCloudsCollector
from app.collectors.firms import FIRMSCollector
from app.collectors.firms import load_settings as load_firms_settings
from app.collectors.flood_air import (
    OpenMeteoAirQualityCollector,
    OpenMeteoFloodCollector,
    USGSVolcanoCollector,
    is_in_cams_europe,
)
from app.collectors.georisques import GeorisquesCollector
from app.collectors.geosphere import GeoSphereCollector
from app.collectors.grid import (
    ALLOWED_FORECAST_GRIDS_DEG,
    DEFAULT_FORECAST_GRID_DEG,
    DEFAULT_RAIN_NOWCAST_GRID_DEG,
    FINE_FORECAST_GRID_DEG,
    grid_step_from_env,
    is_grid_node,
    snap_to_grid,
)
from app.collectors.health import ECDCHealthCollector
from app.collectors.health_cdc import CDCNoticesCollector
from app.collectors.hubeau import HubEauHydrometryCollector, HubEauPiezometryCollector
from app.collectors.jtwc import JTWCCollector
from app.collectors.kartverket_tides import KartverketTidesCollector
from app.collectors.kept import attach_kept_answers
from app.collectors.knmi import KNMICollector, knmi_key_from_env
from app.collectors.madininair_sargassum import MadininairSargassumCollector
from app.collectors.map_image_store import MapImageStore, map_images_dir_from_env
from app.collectors.marine import OpenMeteoMarineCollector
from app.collectors.meteo_gateway import MeteoGatewayRainCollector, meteo_gateway_url_from_env, quarter_hour_amounts
from app.collectors.meteoalarm import MeteoAlarmCapCollector, MeteoAlarmCollector
from app.collectors.meteofrance import MeteoFranceVigilanceCollector, meteofrance_key_from_env
from app.collectors.meteofrance_bra import KEY_ENV, MeteoFranceBRACollector, massif_code, meteofrance_bra_key_from_env
from app.collectors.meteofrance_buoys import MeteoFranceBuoysCollector, meteofrance_buoys_key_from_env
from app.collectors.meteofrance_cloud_field import MeteoFranceCloudFieldCollector, cloud_field_key_from_env
from app.collectors.meteofrance_ensemble import MeteoFranceEnsembleCollector
from app.collectors.meteofrance_ensemble import compact as compact_probabilities
from app.collectors.meteofrance_forests import MeteoFranceForestsCollector
from app.collectors.meteofrance_lightning import MeteoFranceLightningCollector, in_arome_domain, storms_key_from_env
from app.collectors.meteofrance_lightning import compact as compact_storms
from app.collectors.meteofrance_obs import MeteoFranceObsCollector, meteofrance_obs_key_from_env
from app.collectors.meteofrance_overseas import (
    MeteoFranceOverseasCollector,
    in_overseas_box,
    merge_overseas_bundle,
    meteo_overseas_enabled_from_env,
)
from app.collectors.meteofrance_overseas_vigilance import (
    MeteoFranceOverseasVigilanceCollector,
    overseas_vigilance_enabled_from_env,
)
from app.collectors.meteofrance_radar import FRANCE as RADAR_FRANCE
from app.collectors.meteofrance_radar import MeteoFranceRadarCollector, credits_of, overseas_area_of, world_area_of
from app.collectors.meteofrance_radar import tile_path as radar_tile_path
from app.collectors.meteofrance_rain_field import MeteoFranceRainFieldCollector, rain_field_key_from_env
from app.collectors.meteofrance_rain_nowcast import MeteoFranceRainNowcastCollector, nowcast_key_from_env
from app.collectors.meteofrance_shortterm import MeteoFranceShortTermCollector
from app.collectors.meteofrance_sim import MeteoFranceSimCollector
from app.collectors.meteofrance_snow import (
    MeteoFranceNivoCollector,
    MeteoFranceSnowModelCollector,
    MeteoFranceSnowPostsCollector,
)
from app.collectors.meteofrance_station_daily import MeteoFranceStationDailyCollector
from app.collectors.meteofrance_uv import MeteoFranceUvCollector, meteofrance_uv_key_from_env
from app.collectors.meteofrance_weather import (
    MeteoFranceWeatherCollector,
    in_france_box,
    merge_france_bundle,
    meteo_weather_enabled_from_env,
    with_code_hours,
    with_freezing_level,
    with_later_temperatures,
    with_medium_hours,
    with_past_pressure,
    with_rain_hours,
    with_sky_hours,
    with_temp_hours,
    with_uv_and_rain_probability,
)
from app.collectors.meteofrance_weather import (
    with_day_winds as with_france_day_winds,
)
from app.collectors.meteofrance_wind_field import MeteoFranceWindFieldCollector, wind_field_key_from_env
from app.collectors.metservice import MetServiceCollector, metservice_enabled_from_env
from app.collectors.nasa_gibs_imerg import NasaGibsImergCollector, observed_rain_enabled
from app.collectors.ndbc import NdbcCollector
from app.collectors.nhc import NHCCollector
from app.collectors.night_rain import with_night_rain
from app.collectors.nve_avalanche import NVEAvalancheCollector
from app.collectors.open_meteo_hosts import without_public_fallback
from app.collectors.radar_half_hour import HORIZON_MINUTES as RADAR_HALF_HOUR_MINUTES
from app.collectors.radar_half_hour import RadarHalfHourCollector
from app.collectors.radar_half_hour import quarter_hour_amounts as half_hour_amounts
from app.collectors.rain_chance import RainChance, credit_of_corrected_hours
from app.collectors.rain_mean import RainMeanReader, RainOfModels, with_mean_rain
from app.collectors.rain_mean import enabled as rain_mean_enabled
from app.collectors.refmar import RefmarCollector
from app.collectors.sea_level_networks import SeaLevelNetworkCollector
from app.collectors.seismic import EMSCCollector, EMSCRegionalCollector, USGSCollector, emsc_regional_enabled_from_env
from app.collectors.smhi import SMHICollector
from app.collectors.space_weather import NOAASWPCCollector
from app.collectors.station_networks import StationNetworkCollector
from app.collectors.surf import SurfForecastCollector
from app.collectors.swic import SwicCollector
from app.collectors.swic_registry import SwicRegistryCollector, wmo_sources_from_env
from app.collectors.travel import (
    SMARTRAVELLER_NOT_READ,
    SMARTRAVELLER_OFF_REASON,
    CanadaTravelCollector,
    FCDOTravelCollector,
    NetherlandsTravelCollector,
    SmartravellerCollector,
    USTravelCollector,
    smartraveller_enabled_from_env,
)
from app.collectors.tsunami import TsunamiCollector
from app.collectors.vigicrues import VigicruesCollector
from app.collectors.vigieau import (
    LEGAL_NOTE as VIGIEAU_LEGAL_NOTE,
)
from app.collectors.vigieau import (
    VIGIEAU_COUNTRIES,
    VigiEauCollector,
    VigiEauZonesResult,
    departments_now,
    point_status_of,
    result_now,
    unread_point_status,
)
from app.collectors.vigieau import (
    filter_zones as filter_vigieau_zones,
)
from app.collectors.vigieau import (
    latest_as_of as latest_vigieau_as_of,
)
from app.collectors.warm_snow import without_warm_snow
from app.collectors.weather import (
    CLOUDS_STALE_MAX_AGE_S,
    MAX_FORECAST_DAYS,
    MetNorwayCollector,
    OpenMeteoCollector,
    RainViewerCollector,
    as_stale_bundle,
    code_hourly_of,
    rain_hourly_of,
    rainviewer_enabled_from_env,
    sky_hourly_of,
    split_hourly_series,
    temp_hourly_of,
)
from app.collectors.yesterday import compared_with_yesterday
from app.models.activities import ActivitiesForecast
from app.models.avalanches import (
    AvalancheCellRegion,
    AvalancheQuery,
    AvalancheRegion,
    AvalancheResponse,
    AvalancheSourceId,
    AvalancheStatus,
)
from app.models.drought import (
    DROUGHT_LEVEL_RANK,
    DroughtCellPart,
    DroughtDepartmentsResponse,
    DroughtLevel,
    DroughtProfile,
    DroughtResponse,
    DroughtStatus,
    DroughtWaterType,
    restrictions_in_force_for,
    worst_drought_level,
)
from app.models.earthquakes import EarthquakesQuery, EarthquakesResponse
from app.models.ensemble import Probabilities
from app.models.events import EventsQuery, EventsResponse
from app.models.forecast import HazardForecast
from app.models.places import WatchedPoint, WatchedPointUpsertRequest
from app.models.pollens import PollensResponse
from app.models.schemas import (
    POINTS_DAYS_DEFAULT,
    POINTS_HOURS_DEFAULT,
    SEVERITY_RANK,
    AirQualityStatus,
    CAPAlert,
    CAPArea,
    CAPFeedResponse,
    CAPInfo,
    CircuitState,
    CurrentWeather,
    DeviceType,
    FloodRiskStatus,
    GeoJSONFeature,
    GeoJSONFeatureCollection,
    GeoJSONPointGeometry,
    GlobalStatus,
    GPSCoordinates,
    HazardAlert,
    HazardCategory,
    HistoryResponse,
    HourlyWeatherPoint,
    MarineConditions,
    MonitoredZoneConfig,
    MonitoredZoneUpsertRequest,
    PointResponse,
    PointsHour,
    PointsPlace,
    PointsResponse,
    ProviderHealth,
    RainNowcast,
    SeverityLevel,
    SimulationRequest,
    SimulationResponse,
    SimulationScenario,
    SnapshotResponse,
    SpaceWeatherStatus,
    StaleSource,
    ZoneWeather,
)
from app.models.shortterm import ShortTerm
from app.models.storms import Storms
from app.models.watch import WatchedPointsStatus, WatchedSource
from app.services import activities as activities_service
from app.services import surf as surf_service
from app.services.aurora import AuroraService
from app.services.beach_wind import BeachWind
from app.services.beach_wind import enabled as beach_wind_enabled
from app.services.budget_memory import BudgetMemory
from app.services.cloud_image import (
    CloudImageReader,
    current_with,
    dry_around,
    dry_now,
    hours_with,
    is_sky,
    light_with,
    night_keeps_overcast,
)
from app.services.earthquakes import build_earthquakes, ids_within, is_felt_only
from app.services.eclipses import EclipseService
from app.services.embedded_frame import serialize_embedded_frame
from app.services.events import count as count_events
from app.services.events import group_hazards, group_warnings, sorted_events
from app.services.events_cache import EventsAnswers
from app.services.fires import NEARBY_RADIUS_DEFAULT_KM, FireService
from app.services.forecast_archive import SurfForecastArchive
from app.services.forecasts import empty as empty_forecast
from app.services.forecasts import has_storm_forecast, has_tsunami_forecast, storm_forecast, tsunami_forecast
from app.services.forest_fire import NUTS3_TO_DEPARTMENT
from app.services.geodesy import (
    deduplicate_hazards,
    enrich_hazard_for_point,
    haversine_km,
)
from app.services.geoindex import CountryIndex, GeometryIndex, default_countries, default_geometries
from app.services.gust_mean import enabled as gust_mean_enabled
from app.services.gust_mean import with_mean_gusts
from app.services.health import HealthService
from app.services.icon_certainty import ScenarioShareFile, with_icon_certainty
from app.services.icon_certainty import file_from_env as icon_certainty_file
from app.services.means_told import SERVED, means_told
from app.services.measured_fog import measured_fog, read_visibility
from app.services.moon import moon_sky
from app.services.places import FaultIndex, NearPlacesService, PlaceSettings
from app.services.provider_history import ProviderHistory
from app.services.rain_now import RainNow, forecast_step_now, measured_rain_now, weather_code_now
from app.services.rain_soon import read_steps
from app.services.storage_wal import DEFAULT_WATCHLIST_SEED, SQLiteWALStorage
from app.services.temperature_mean_served import TemperatureMeanReader, TemperaturesOfModels, with_mean_temperature
from app.services.temperature_mean_served import days_of as temperature_mean_days
from app.services.temperature_mean_served import enabled as temperature_mean_enabled
from app.services.temperature_mean_served import names_told as temperature_names_told
from app.services.towns_weather import TownsWeatherService, load_towns, self_hosted_forecast_url
from app.services.travel import TravelService
from app.services.travel_store import TravelStore
from app.services.vigilance import NWS_COUNTRY, TSUNAMI_SOURCE, VigilanceService
from app.services.vigilance_archive import VigilanceArchive
from app.services.watch import SourceReads, build_status, candidate_ids, parse_window_days
from app.services.wind_direction_mean import WindDirectionReader, WindsOfModels, with_mean_direction
from app.services.wind_direction_mean import enabled as wind_direction_enabled

T = TypeVar("T")
Block = TypeVar("Block", MarineConditions, AirQualityStatus, FloodRiskStatus)

log = logging.getLogger(__name__)

# How often a hazard set served again from memory is written to the history again, to keep its "last seen active" time
# (``updated_utc``) current for the windows of ``recent_hazard_points``.
HAZARD_RECORD_REFRESH_S = 60.0

# The longest ``/v1/point`` waits for the river discharge (GloFAS, ``flood_risk``) before it answers without it. The block never
# enters ``local_alert_level``; the source takes up to its 6 s time-out when it is slow, and while its circuit is open one request
# a minute (the probe) is let through. The read goes on in its own task after the wait (see ``get_flood_risk_safe``).
FLOOD_POINT_WAIT_S = 0.6

# How old the last answer of a source may be to be served, stale, once the source fails. A stale answer never reads as a fresh one
# (as ADR 0094 for the hourly part): it is marked with its age, and a hazard source that serves one is not counted among those that
# answered. Past the ceiling the source gives nothing, as when it never answered. A hazard source is read every 1 to 10 minutes;
# the ceilings are about what its answer still says:
# - volcanoes (USGS elevated alerts): 24 h. An alert level changes over days or weeks, and a volcano that leaves the list is no
#   longer in alert: a day-old list still says what is in alert, and the coverage says it is old;
# - earthquakes, GDACS, the NWS alerts, the cyclones and the tsunami messages: 6 h. A cyclone advisory comes every 6 h and the other
#   feeds change by the minute: past two advisories, an old list says nothing useful any more;
# - the Kp of NOAA SWPC: 3 h, one Kp interval. Past it a newer interval has closed: the value served would be the one before. The
#   age of the Kp is counted from the start of its interval (``time_tag``), not from the read of the file (``_kp_age_within``).
# Within its ceiling, an alert whose notice has ended (an NWS alert past its ``expires`` and ``ends``, a tsunami event past the end of
# its latest message) is left out all the same (``_in_force``).
HAZARD_STALE_MAX_AGE_S: dict[str, int] = {"usgs_volcano_gvp": 24 * 3600}
HAZARD_STALE_MAX_AGE_DEFAULT_S = 6 * 3600
SPACE_WEATHER_STALE_MAX_AGE_S = 3 * 3600
# The oldest answer whose "now" is still given as the current weather, and whose warning (sea, air) still raises the level: ours, the
# ceiling of the hazards.
CURRENT_STALE_MAX_AGE_S = 6 * 3600
# The oldest answer of the sea, the air and the rivers still served (marked stale, with its age): ours.
BLOCK_STALE_MAX_AGE_S = 24 * 3600


def _hazard_inputs(
    source_lists: list[Optional[list[Any]]],
    simulated: Optional[list[Any]],
    zones: list[Any],
    fires: Any,
    place_settings: Any,
    storage: Any,
) -> tuple[Any, ...]:
    """What the fused hazards are made from, as the objects themselves (compared by identity, never by value)."""
    return (
        *source_lists,
        simulated,
        len(simulated) if simulated is not None else 0,
        zones,
        len(zones),
        fires,
        place_settings,
        storage,
    )


@dataclass
class _HazardMemo:
    """The fused, annotated hazards of the last reading, with the inputs they were made from."""

    inputs: tuple[Any, ...]
    hazards: tuple[Any, ...]
    recorded_at: float

    def matches(self, inputs: tuple[Any, ...]) -> bool:
        """True when every input is the same object (or the same length) as last time."""
        return len(inputs) == len(self.inputs) and all(
            a is b or (isinstance(a, int) and a == b) for a, b in zip(inputs, self.inputs, strict=True)
        )


def _stale_records(collectors: Sequence[Any], values: Sequence[Any], stale: Sequence[StaleSource]) -> dict[str, StaleSource]:
    """The ids of the hazards listed by a source served stale and by no source that answered, with that source and the age of its
    answer (the youngest when several stale sources list the same id). Empty when no source is stale."""
    if not stale:
        return {}
    stale_of = {s.provider: s for s in stale}
    fresh_ids: set[str] = set()
    found: dict[str, StaleSource] = {}
    for collector, value in zip(collectors, values, strict=True):
        if not isinstance(value, list):
            continue
        source = stale_of.get(collector.provider_id)
        if source is None:
            fresh_ids.update(h.id for h in value)
            continue
        for h in value:
            held = found.get(h.id)
            if held is None or source.fetched_age_s < held.fetched_age_s:
                found[h.id] = source
    return {hazard_id: source for hazard_id, source in found.items() if hazard_id not in fresh_ids}


def _stale_of(hazards: Sequence[HazardAlert], stale_by_id: Mapping[str, StaleSource]) -> dict[str, StaleSource]:
    """The fused hazards whose record comes from a source served stale (a fused hazard keeps the id of the record it shows)."""
    return {h.id: stale_by_id[h.id] for h in hazards if h.id in stale_by_id} if stale_by_id else {}


def _seen_now(hazards: Sequence[HazardAlert], stale_by_id: Mapping[str, StaleSource]) -> Sequence[HazardAlert]:
    """The hazards a source that answered lists now: those to write to the history as seen now."""
    return [h for h in hazards if h.id not in stale_by_id] if stale_by_id else hazards


def _stale_properties(source: Optional[StaleSource]) -> dict[str, Any]:
    """``stale`` and ``fetched_age_s`` of a hazard whose record comes from a source served stale; nothing for any other."""
    return {} if source is None else {"stale": True, "fetched_age_s": source.fetched_age_s}


def _past_now(block: MarineConditions | AirQualityStatus) -> bool:
    """Whether the answer a block comes from is too old to say how things are now (``CURRENT_STALE_MAX_AGE_S``)."""
    return (block.fetched_age_s or 0) > CURRENT_STALE_MAX_AGE_S


def _servable(block: Optional[Block]) -> Optional[Block]:
    """The block, or ``None`` when the answer it comes from is older than ``BLOCK_STALE_MAX_AGE_S``: unknown, as with none held."""
    return None if block is None or (block.fetched_age_s or 0) > BLOCK_STALE_MAX_AGE_S else block


NOT_READ_SINCE = (
    "The source of the avalanche bulletins cannot be read right now and the last answer held has no bulletin in force here: "
    "whether one is in force now is not known."
)


def _more_recent(bundle: dict[str, Any], other: dict[str, Any]) -> bool:
    """Whether the current conditions of ``bundle`` were read after those of ``other`` (no age: a fresh answer)."""
    return (bundle.get("current_age_s") or 0) < (other.get("current_age_s") or 0)


def _without_what_is_over(bundle: dict[str, Any], utc_offset_s: Optional[int], now_s: float) -> dict[str, Any]:
    """The weather bundle without what an old answer says of a time that is over: the current conditions past
    ``CURRENT_STALE_MAX_AGE_S`` (unknown then), the rain of an hour that has ended, and the days before today at the place. The
    days to come are kept whatever their age (``daily_age_s`` gives it): a forecast made yesterday is still one of tomorrow."""
    out = dict(bundle)
    if (bundle.get("current_age_s") or 0) > CURRENT_STALE_MAX_AGE_S:
        out["current"] = None
    start = bundle.get("rain_next_60m_start_utc")
    steps = bundle.get("rain_next_60m")
    if steps and bundle.get("current_age_s") is not None and (start is None or now_s >= start + 900 * len(steps)):
        out["rain_next_60m"] = out["rain_next_60m_start_utc"] = None
    offset = bundle.get("utc_offset_s")
    if offset is None:
        offset = utc_offset_s or 0  # unknown: the days of the answer are those of UTC (MET Norway)
    today = datetime.fromtimestamp(now_s + offset, tz=timezone.utc).date()
    # A fresh answer, an hour old at most, can only be a day behind: read before midnight and served after it.
    first_over = "" if bundle.get("daily_age_s") is not None else (today - timedelta(days=1)).isoformat()
    out["daily_10d"] = [day for day in bundle.get("daily_10d") or [] if not first_over <= day.date < today.isoformat()]
    return out


def _cap_time(epoch_s: int) -> str:
    """A time of a CAP 1.2 message (``sent``, ``effective``): whole seconds, UTC written ``-00:00`` (§3.3.2: "The timezone for UTC MUST
    be represented as "-00:00"", never ``Z``; ``+00:00`` is the same instant, which the text of the standard does not allow)."""
    return datetime.fromtimestamp(epoch_s, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + "-00:00"


def _served_stale(collector: Any) -> bool:
    """Whether the value ``collector.fetch()`` just handed back is its last answer, served stale (the same test as the readings of
    ``_note_source_reads``): the read said so (``served_stale``: after a failure, with the call budget used up, or the copy kept
    before a restart), or the last request failed, or the circuit keeps the provider from being asked."""
    served = getattr(collector, "served_stale", None)
    if callable(served) and served() is True:
        return True
    return collector.consecutive_failures > 0 or collector.circuit_state != CircuitState.CLOSED


@dataclass(frozen=True)
class HazardReading:
    """One reading of the hazard sources: the hazards, the sources that answered, the sources polled, and the sources whose last
    answer is served stale (their hazards are in the list, they are not counted among those that answered)."""

    hazards: list[HazardAlert]
    sources_ok: int
    sources_total: int
    stale: tuple[StaleSource, ...] = ()
    # The hazards whose record (id, title, position, time) comes from a source served stale and from no source that answered: their id,
    # the source and the age of its answer (the youngest, when several stale sources list it). Empty while every source answers.
    stale_hazards: Mapping[str, StaleSource] = field(default_factory=dict)

EVENTS_NOTE = (
    "The events are Vigie's own grouping (ADR 0012): `title`, `level`, `areas_count`, the period and `bbox` are worked out (listed in "
    "`derived`); the warnings and hazards inside are as their sources gave them. A source that does not answer is in `coverage`: its "
    "warnings are missing, which is not \"nothing in force\". A MeteoAlarm warning has its words once its CAP document is read (at most "
    "40 new ones per request). This is not an official warning service: follow the warnings of your national authorities."
)

DEFAULT_MONITORED_ZONES: list[dict[str, Any]] = list(DEFAULT_WATCHLIST_SEED)

# A kept snapshot is served at most this long (its ``server_utc`` is the time it was made): the scheduler makes it again each cycle.
SNAPSHOT_MAX_AGE_S = 90.0
# The fields of an hour of ``/v1/points``: copied from an hour already validated, not validated again (``model_construct``).
POINTS_HOUR_FIELDS = set(PointsHour.model_fields)

DEVICE_DEFAULT_MAX_HAZARDS: dict[DeviceType, int] = {
    DeviceType.WAVESHARE_7B: 15,
    DeviceType.TAB5: 15,
    DeviceType.MARINE: 12,
    DeviceType.WEB: 50,
    DeviceType.GENERIC: 15,
}


def first_known(*values: Optional[float]) -> Optional[float]:
    """The first of ``values`` that is known (0 is)."""
    return next((v for v in values if v is not None), None)


async def _or_none(awaitable: Awaitable[T]) -> Optional[T]:
    """Await ``awaitable`` and return ``None`` if it raises: an unavailable provider means unknown."""
    try:
        return await awaitable
    except Exception:
        return None


# The nodes of VigiEau's grid asked at most for the part of a cell inside its territories (ADR 0092): the cell of a 0.05° node holds
# nine nodes of 0.02°; near a border the nearest ones may be in no zone (Halluin, 2026-12-18: the third).
CELL_PART_MAX_NODES = 3
QUAY_MARGIN_DEG = 0.001  # about 100 m: the drawing of a coast (Monaco)
CELLS_IN_NO_ZONE_MAX = 4096  # the cells of the coast remembered as holding no zone; past it the memory starts again
NODE_JUST_ASKED_S = 60.0  # an answer of the node this recent was given in the same state of VigiEau as the rest of the cell


def _grid_values(low: float, high: float, step: float) -> list[float]:
    """The multiples of ``step`` from ``low`` to ``high``, both included, rounded as the grid writes them."""
    first = math.ceil(round(low / step, 9))
    last = math.floor(round(high / step, 9))
    return [round(k * step, 6) for k in range(first, last + 1)]


async def _none_coro() -> None:
    """Awaitable that yields ``None`` (placeholder for an optional provider that was not requested)."""
    return None


def _forecast_elevation(asked_m: Optional[int], bundle: Optional[dict[str, Any]]) -> Optional[int]:
    """The altitude the temperatures of ``bundle`` are given for (``forecast_elevation_m`` of ``/v1/point``); ``None`` when unknown."""
    if not bundle:
        return None
    metres = first_known(asked_m, bundle.get("place_elevation_m"), bundle.get("node_elevation_m"))
    return None if metres is None else round(metres)


def _read_at(bundle: dict[str, Any], grid_deg: float) -> dict[str, Any]:
    """``bundle`` saying the step of the grid its provider read it at (``forecast_grid_deg`` of ``/v1/point``, ADR 0098): the
    provider's own, MET Norway's when MET Norway answered. A bundle that says it already (the gateway's) is left as it is; the
    collector's cached object is never changed (a copy)."""
    if bundle.get("forecast_grid_deg") is not None:
        return bundle
    return {**bundle, "forecast_grid_deg": grid_deg}


# The credit of the radar read for the rain of now (ADR 0082): the mosaic of Météo-France in France and in the Antilles.
RADAR_NOW_CREDIT = "meteofrance_radar"


def rain_nowcast_of(
    weather_bundle: Optional[Mapping[str, Any]],
    radar_meta: Mapping[str, Any],
    rain_now: Optional[RainNow] = None,
    now_s: Optional[float] = None,
) -> RainNowcast:
    """The ``rain_nowcast`` block of a point: the rain of the next hour of its weather bundle (of the next half hour, from
    Météo-France's radar extended by Vigie, when the bundle has it: ``_with_radar_half_hour``), and the radar frame of
    ``radar_meta`` (empty: no radar field). The same block for ``/v1/point`` and, without radar, for ``/v1/points``.

    ``rain_now``: what the radar measured at the place (ADR 0082), which says whether it rains now; without it, the 5-minute step
    of the forecast holding ``now_s`` does."""
    block = _rain_steps_of(weather_bundle, radar_meta)
    return _with_rain_now(block, rain_now, now_s)


def _with_rain_now(block: RainNowcast, rain_now: Optional[RainNow], now_s: Optional[float]) -> RainNowcast:
    """``wet_now`` of a ``rain_nowcast`` block: from the radar when it was read (rain measured on the place, or the forecast's step of
    now wet with a shower measured close by: ``RainNow.wet_with``, ADR 0100), else the forecast's step of now."""
    if rain_now is not None:
        wet = rain_now.wet_with(forecast_step_now(block.start_utc, block.rate_5m_mm_h, now_s))
        return block.model_copy(
            update={
                "wet_now": wet,
                "wet_now_source": "radar",
                "radar_utc": rain_now.image_utc,
                "radar_mm_h": rain_now.at_mm_h,
                "radar_near_mm_h": rain_now.near_mm_h,
                "radar_far_mm_h": rain_now.far_mm_h,
                # rain now is rain within the hour, whatever the forecast's steps say
                "rain_expected_60m": True if wet else block.rain_expected_60m,
                "attribution": merge_credits(block.attribution, credit_text(RADAR_NOW_CREDIT)),
            }
        )
    if now_s is None or block.rate_5m_mm_h is None or block.start_utc is None:
        return block
    forecast = read_steps(block.start_utc, block.rate_5m_mm_h, now_s).wet_now
    if forecast is None:
        return block
    return block.model_copy(update={"wet_now": forecast, "wet_now_source": "forecast"})


def _with_measured_rain(
    current: CurrentWeather, rain_now: Optional[RainNow], forecast_now_mm_h: Optional[float] = None
) -> CurrentWeather:
    """The current weather with its weather code set by the radar where it was read, the forecast's step of now
    (``forecast_now_mm_h``) taken in (``weather_code_now``, ADR 0082, 0100 and 0101)."""
    code = weather_code_now(current.weather_code, rain_now, current.temp_c, forecast_now_mm_h)
    if code == current.weather_code:
        return current
    return current.model_copy(update={"weather_code": code, "model_weather_code": current.weather_code})


def _with_rain_in_progress(
    bundle: dict[str, Any], current: Optional[CurrentWeather], rain: RainNowcast, now_s: float
) -> dict[str, Any]:
    """The bundle with the hour in progress told rainy when it rains now: its code is then the one of ``current``. The forecast can have
    that hour dry, and a client that draws it would show clouds beside "it rains" (ADR 0127). The bundle, which the caches share, is
    never changed: a copy is, or the very same object when there is nothing to change."""
    code = None if current is None else current.weather_code
    if not rain.wet_now or code is None or code < 51:
        return bundle
    first = int(now_s // 3600) * 3600
    hours = bundle.get("hourly_all") or []
    if not any(hour.time_utc == first and hour.weather_code is not None and hour.weather_code < 51 for hour in hours):
        return bundle
    return {**bundle, "hourly_all": [h.model_copy(update={"weather_code": code}) if h.time_utc == first else h for h in hours]}


def _rain_steps_of(weather_bundle: Optional[Mapping[str, Any]], radar_meta: Mapping[str, Any]) -> RainNowcast:
    """The steps of the ``rain_nowcast`` block, as the forecast gives them, without ``wet_now``."""
    radar_credit = (
        credit_text(*radar_meta.get("credit", RADAR))
        if radar_meta.get("radar_tile_url_template") or radar_meta.get("radar_timestamp_utc") is not None
        else None
    )
    half_hour = weather_bundle.get("rain_half_hour") if weather_bundle else None
    if half_hour is not None:
        steps = half_hour_amounts(half_hour.mm_h)
        return RainNowcast(
            interval_minutes=15,
            horizon_minutes=RADAR_HALF_HOUR_MINUTES,
            start_utc=half_hour.start_utc,
            mm_per_step=steps,
            rate_5m_mm_h=half_hour.mm_h,
            # rain within the half hour is rain within the hour; a dry half hour says nothing of the rest of the hour
            rain_expected_60m=True if any(v > 0.05 for v in steps) else None,
            max_mm_h=round(max(half_hour.mm_h), 2),
            radar_tile_url_template=radar_meta.get("radar_tile_url_template"),
            radar_timestamp_utc=radar_meta.get("radar_timestamp_utc"),
            # the steps come from the radar extended by Vigie alone, not from the weather provider of the point
            attribution=merge_credits(credit_text(*RAIN_RADAR_HALF_HOUR), radar_credit),
        )
    rain_steps: Optional[list[float]] = weather_bundle.get("rain_next_60m") if weather_bundle else None
    # Twelve 5-minute rates only when the rain comes from Météo-France PIAF (``_with_piaf_rain``)
    rain_rates: Optional[list[float]] = (
        weather_bundle.get("rain_rate_5m_mm_h") if weather_bundle and rain_steps is not None else None
    )
    return RainNowcast(
        interval_minutes=15,
        start_utc=weather_bundle.get("rain_next_60m_start_utc") if weather_bundle and rain_steps is not None else None,
        mm_per_step=rain_steps,
        rate_5m_mm_h=rain_rates,
        rain_expected_60m=None if rain_steps is None else any(v > 0.05 for v in rain_steps),
        max_mm_h=None
        if rain_steps is None
        else (round(max(rain_rates), 2) if rain_rates is not None else round(max(rain_steps) * 4.0, 2)),
        radar_tile_url_template=radar_meta.get("radar_tile_url_template"),
        radar_timestamp_utc=radar_meta.get("radar_timestamp_utc"),
        # the rain steps come from the weather provider (Open-Meteo, and PIAF when it gave the rain), the radar fields from RainViewer
        attribution=merge_credits(
            weather_bundle.get("attribution") if weather_bundle and rain_steps is not None else None, radar_credit
        ),
    )


# ``/v1/points``: places read at a time, and the longest a place is waited for (a cold place in France asks the Météo-France
# gateway, Open-Meteo's daily and hourly parts and PIAF, each with its own timeout; this bounds the whole).
POINTS_CONCURRENCY = 8
POINTS_TIMEOUT_S = 25.0


class AggregatorService:
    """Central multi-provider orchestrator and SQLite persistence of the Vigie API."""

    def __init__(
        self,
        usgs: Optional[USGSCollector] = None,
        emsc: Optional[EMSCCollector] = None,
        emsc_regional: Optional[EMSCRegionalCollector] = None,
        emsc_regional_enabled: Optional[bool] = None,
        gdacs: Optional[GDACSCollector] = None,
        noaa_nws: Optional[NOAANWSCollector] = None,
        volcano: Optional[USGSVolcanoCollector] = None,
        open_meteo: Optional[OpenMeteoCollector] = None,
        met_norway: Optional[MetNorwayCollector] = None,
        rainviewer: Optional[RainViewerCollector] = None,
        marine: Optional[OpenMeteoMarineCollector] = None,
        surf: Optional[SurfForecastCollector] = None,
        refmar: Optional[RefmarCollector] = None,
        kartverket_tides: Optional[KartverketTidesCollector] = None,
        coops_tides: Optional[CoopsTidesCollector] = None,
        candhis: Optional[CandhisCollector] = None,
        ndbc: Optional[NdbcCollector] = None,
        flood: Optional[OpenMeteoFloodCollector] = None,
        eclipse_clouds: Optional[EclipseCloudsCollector] = None,
        air_quality: Optional[OpenMeteoAirQualityCollector] = None,
        swpc: Optional[NOAASWPCCollector] = None,
        storage: Optional[SQLiteWALStorage] = None,
        db_path: Optional[str | Path] = None,
        rainviewer_enabled: Optional[bool] = None,
        metservice_enabled: Optional[bool] = None,
        smartraveller_enabled: Optional[bool] = None,
        meteoalarm: Optional[MeteoAlarmCollector] = None,
        meteoalarm_cap: Optional[MeteoAlarmCapCollector] = None,
        dwd: Optional[DWDCollector] = None,
        eccc: Optional[ECCCCollector] = None,
        metservice: Optional[MetServiceCollector] = None,
        knmi: Optional[KNMICollector] = None,
        smhi: Optional[SMHICollector] = None,
        geosphere: Optional[GeoSphereCollector] = None,
        meteofrance: Optional[MeteoFranceVigilanceCollector] = None,
        meteofrance_overseas_vigilance: Optional[MeteoFranceOverseasVigilanceCollector] = None,
        meteofrance_obs: Optional[MeteoFranceObsCollector] = None,
        station_networks: Optional[dict[str, StationNetworkCollector]] = None,
        sea_level_networks: Optional[dict[str, SeaLevelNetworkCollector]] = None,
        meteofrance_bra: Optional[MeteoFranceBRACollector] = None,
        meteofrance_buoys: Optional[MeteoFranceBuoysCollector] = None,
        meteo_gateway: Optional[MeteoGatewayRainCollector] = None,
        meteofrance_weather: Optional[MeteoFranceWeatherCollector] = None,
        meteofrance_uv: Optional[MeteoFranceUvCollector] = None,
        meteofrance_wind_field: Optional[MeteoFranceWindFieldCollector] = None,
        meteofrance_rain_field: Optional[MeteoFranceRainFieldCollector] = None,
        meteofrance_cloud_field: Optional[MeteoFranceCloudFieldCollector] = None,
        meteofrance_rain_nowcast: Optional[MeteoFranceRainNowcastCollector] = None,
        meteofrance_lightning: Optional[MeteoFranceLightningCollector] = None,
        nasa_gibs_imerg: Optional[NasaGibsImergCollector] = None,
        meteofrance_radar: Optional[MeteoFranceRadarCollector] = None,
        meteofrance_shortterm: Optional[MeteoFranceShortTermCollector] = None,
        meteofrance_overseas: Optional[MeteoFranceOverseasCollector] = None,
        radar_half_hour: Optional[RadarHalfHourCollector] = None,
        meteofrance_ensemble: Optional[MeteoFranceEnsembleCollector] = None,
        meteofrance_station_daily: Optional[MeteoFranceStationDailyCollector] = None,
        meteofrance_forests: Optional[MeteoFranceForestsCollector] = None,
        meteofrance_snow_model: Optional[MeteoFranceSnowModelCollector] = None,
        meteofrance_nivo: Optional[MeteoFranceNivoCollector] = None,
        meteofrance_snow_posts: Optional[MeteoFranceSnowPostsCollector] = None,
        meteofrance_sim: Optional[MeteoFranceSimCollector] = None,
        atmo_pollen: Optional[AtmoPollenCollector] = None,
        madininair_sargassum: Optional[MadininairSargassumCollector] = None,
        georisques: Optional[GeorisquesCollector] = None,
        asnr_nuclear: Optional[AsnrNuclearNoticesCollector] = None,
        hubeau_hydrometry: Optional[HubEauHydrometryCollector] = None,
        hubeau_piezometry: Optional[HubEauPiezometryCollector] = None,
        vigicrues: Optional[VigicruesCollector] = None,
        vigieau: Optional[VigiEauCollector] = None,
        slf_avalanche: Optional[SLFAvalancheCollector] = None,
        euregio_avalanche: Optional[EuregioAvalancheCollector] = None,
        nve_avalanche: Optional[NVEAvalancheCollector] = None,
        nhc: Optional[NHCCollector] = None,
        jtwc: Optional[JTWCCollector] = None,
        tsunami: Optional[TsunamiCollector] = None,
        swic: Optional[SwicCollector] = None,
        swic_registry: Optional[SwicRegistryCollector] = None,
        wmo_sources: Optional[str] = None,
        firms: Optional[FIRMSCollector] = None,
        countries: Optional[CountryIndex] = None,
        geometries: Optional[GeometryIndex] = None,
        place_settings: Optional[PlaceSettings] = None,
        faults: Optional[FaultIndex] = None,
        swpc_ovation: Optional[SWPCOvationCollector] = None,
        swpc_kp_forecast: Optional[SWPCKpForecastCollector] = None,
        swpc_solar_wind: Optional[SWPCSolarWindCollector] = None,
        swpc_alerts: Optional[SWPCAlertsCollector] = None,
        travel_gb: Optional[FCDOTravelCollector] = None,
        travel_us: Optional[USTravelCollector] = None,
        travel_ca: Optional[CanadaTravelCollector] = None,
        travel_au: Optional[SmartravellerCollector] = None,
        travel_nl: Optional[NetherlandsTravelCollector] = None,
        health_ecdc: Optional[ECDCHealthCollector] = None,
        health_cdc: Optional[CDCNoticesCollector] = None,
    ) -> None:
        self.started_at_utc = int(time.time())
        self._points_semaphore: Optional[tuple[asyncio.AbstractEventLoop, int, asyncio.Semaphore]] = None
        # How far the hazards look for the places near them (faults, volcanoes in alert): settings, not
        # sourced facts (``PlaceSettings``). ``faults`` replaces the bundled fault file (a test).
        self.places = NearPlacesService(place_settings or PlaceSettings.from_env(), (lambda: faults) if faults is not None else None)
        # RainViewer is on unless VIGIE_ENABLE_RAINVIEWER turns it off (see ``rainviewer_enabled_from_env``).
        self.rainviewer_enabled = rainviewer_enabled_from_env() if rainviewer_enabled is None else rainviewer_enabled
        # MetService is on unless VIGIE_ENABLE_METSERVICE turns it off (see ``metservice_enabled_from_env``).
        self.metservice_enabled = metservice_enabled_from_env() if metservice_enabled is None else metservice_enabled
        # The services of the WMO registry: ``verified`` (default), ``all`` or ``off`` (see ``wmo_sources_from_env``).
        self.wmo_sources = wmo_sources_from_env() if wmo_sources is None else wmo_sources
        self.usgs = usgs or USGSCollector()
        self.emsc = emsc or EMSCCollector()
        # The felt earthquakes around the Mediterranean (ADR 0076): on unless VIGIE_ENABLE_EMSC_REGIONAL turns them off.
        self.emsc_regional_enabled = emsc_regional_enabled_from_env() if emsc_regional_enabled is None else emsc_regional_enabled
        self.emsc_regional = emsc_regional or EMSCRegionalCollector()
        self.gdacs = gdacs or GDACSCollector()
        self.noaa_nws = noaa_nws or NOAANWSCollector()
        self.volcano = volcano or USGSVolcanoCollector()
        self.open_meteo = open_meteo or OpenMeteoCollector()
        # The rain of the next days in France told by several models (ADR 0125): off unless ``VIGIE_RAIN_MEAN`` is on, read at start.
        certainty_file = icon_certainty_file()
        self.scenario_shares = ScenarioShareFile(certainty_file) if certainty_file is not None else None
        self.rain_mean = RainMeanReader(self.open_meteo) if rain_mean_enabled() and self.open_meteo.self_hosted else None
        # The temperature of two of the next days in France as the mean of several models (ADR 0129): off unless ``VIGIE_TEMPERATURE_MEAN`` is on.
        self.temperature_mean = TemperatureMeanReader(self.open_meteo) if temperature_mean_enabled() and self.open_meteo.self_hosted else None
        # The wind of the next three days in France told by three models, off by default: its direction (``VIGIE_WIND_DIRECTION_MEAN``, ADR 0133) and
        # its gusts of the first two days (``VIGIE_GUST_MEAN``, ADR 0145). Each has its own setting; one read serves both.
        self.tells_wind_direction, self.tells_gusts = wind_direction_enabled(), gust_mean_enabled()
        wind_told = (self.tells_wind_direction or self.tells_gusts) and self.open_meteo.self_hosted
        self.winds_of_models = WindDirectionReader(self.open_meteo) if wind_told else None
        self.met_norway = met_norway or MetNorwayCollector()
        self.rainviewer = rainviewer or RainViewerCollector()
        self.marine = marine or OpenMeteoMarineCollector()
        self.surf = surf or SurfForecastCollector()
        self.refmar = refmar or RefmarCollector()
        # The official tide predictions of Norway and the United States, asked only for a point they may cover (ADR 0073).
        self.kartverket_tides = kartverket_tides or KartverketTidesCollector()
        self.coops_tides = coops_tides or CoopsTidesCollector()
        # The wave buoys of CANDHIS need a key: with no (valid) ``VIGIE_CANDHIS_API_KEY`` there is no collector, ``GET /v1/health``
        # lists the source as disabled and the buoy route says ``not_configured``.
        candhis_key, candhis_problem = candhis_key_from_env()
        if candhis_problem is not None:
            log.warning(candhis_problem)
        self.candhis_off_reason = "no CANDHIS key: set VIGIE_CANDHIS_API_KEY (the Candhis team gives one on request)"
        if candhis is None and candhis_key is not None:
            candhis = CandhisCollector(candhis_key)
        self.candhis = candhis
        self.ndbc = ndbc or NdbcCollector()
        self.flood = flood or OpenMeteoFloodCollector()
        self.air_quality = air_quality or OpenMeteoAirQualityCollector()
        self.swpc = swpc or NOAASWPCCollector()
        # The aurora (ADR 0013): four more SWPC products, one copy each for the whole instance.
        self.swpc_ovation = swpc_ovation or SWPCOvationCollector()
        self.swpc_kp_forecast = swpc_kp_forecast or SWPCKpForecastCollector()
        self.swpc_solar_wind = swpc_solar_wind or SWPCSolarWindCollector()
        self.swpc_alerts = swpc_alerts or SWPCAlertsCollector()
        self.aurora = AuroraService(
            self.swpc_ovation, self.swpc_kp_forecast, self.swpc_solar_wind, self.swpc_alerts, self.clouds_for_aurora
        )
        # NASA's bundled catalogue: no request but the clouds (the 48 hours of the weather, the ensemble, the past years)
        self.eclipse_clouds = eclipse_clouds or EclipseCloudsCollector()
        self.eclipses = EclipseService(self.clouds_for_aurora, self.eclipse_clouds)
        self.meteoalarm = meteoalarm or MeteoAlarmCollector()
        self.meteoalarm_cap = meteoalarm_cap or MeteoAlarmCapCollector()
        self.dwd = dwd or DWDCollector()
        self.eccc = eccc or ECCCCollector()
        self.metservice = metservice or MetServiceCollector()
        # The warnings of KNMI need a key of its data platform: with no ``VIGIE_KNMI_API_KEY`` there is no collector, MeteoAlarm
        # answers for the Netherlands and ``GET /v1/health`` lists the source as disabled.
        knmi_key = knmi_key_from_env()
        if knmi is None and knmi_key is not None:
            knmi = KNMICollector(knmi_key)
        self.knmi = knmi
        self.smhi = smhi or SMHICollector()
        self.geosphere = geosphere or GeoSphereCollector()
        # Météo-France's own vigilance API (DPVigilance v1) needs an API key: without ``VIGIE_METEOFRANCE_API_KEY`` there is no
        # collector and ``MeteoAlarm`` continues to answer for France.
        mf_key, mf_problem = meteofrance_key_from_env()
        if mf_problem is not None:
            log.warning(mf_problem)
        self.meteofrance_off_reason = (
            "no Météo-France API key: set VIGIE_METEOFRANCE_API_KEY (portail-api.meteofrance.fr, DPVigilance v1)"
        )
        if meteofrance is None and mf_key is not None:
            meteofrance = MeteoFranceVigilanceCollector(mf_key)
        self.meteofrance = meteofrance
        # The same key and the other entry points of DPVigilance: the overseas territories (ADR 0036). Off with
        # ``VIGIE_METEOFRANCE_VIGILANCE_OVERSEAS=0``.
        self.meteofrance_overseas_vigilance_off_reason = (
            "no Météo-France API key: set VIGIE_METEOFRANCE_API_KEY (portail-api.meteofrance.fr, DPVigilance v1, overseas feeds)"
            if mf_key is None
            else "switched off with VIGIE_METEOFRANCE_VIGILANCE_OVERSEAS=0"
        )
        if meteofrance_overseas_vigilance is None and mf_key is not None and overseas_vigilance_enabled_from_env():
            meteofrance_overseas_vigilance = MeteoFranceOverseasVigilanceCollector(mf_key)
        self.meteofrance_overseas_vigilance = meteofrance_overseas_vigilance
        mf_obs_key, mf_obs_problem = meteofrance_obs_key_from_env()
        if mf_obs_problem is not None:
            log.warning(mf_obs_problem)
        self.meteofrance_obs_off_reason = (
            "no Météo-France observation key: set VIGIE_METEOFRANCE_OBS_API_KEY (or VIGIE_METEOFRANCE_API_KEY, DPPaquetObs v1)"
        )
        if meteofrance_obs is None and mf_obs_key is not None:
            meteofrance_obs = MeteoFranceObsCollector(mf_obs_key)
        self.meteofrance_obs = meteofrance_obs
        # The ground stations of other countries' national services (ADR 0065): no key, every network unless
        # ``VIGIE_STATION_NETWORKS`` says otherwise; read only when ``GET /v1/stations/wind`` is asked.
        self.station_networks: dict[str, StationNetworkCollector] = (
            station_registry.networks_from_env() if station_networks is None else station_networks
        )
        # The tide gauges of other countries' national services (ADR 0072): no key, every network unless
        # ``VIGIE_SEA_LEVEL_NETWORKS`` says otherwise; read only when ``GET /v1/stations/sea-level`` is asked.
        self.sea_level_networks: dict[str, SeaLevelNetworkCollector] = (
            sea_level_registry.networks_from_env() if sea_level_networks is None else sea_level_networks
        )
        # The Météo-France avalanche bulletins (DPBRA v1) need the same key: without it the massifs are still placed offline and
        # ``/v1/avalanches`` says the source is off.
        bra_key, bra_problem = meteofrance_bra_key_from_env()
        if bra_problem is not None:
            log.warning(bra_problem)
        self.meteofrance_bra_off_reason = f"no Météo-France API key: set {KEY_ENV} (portail-api.meteofrance.fr, DPBRA v1)"
        if meteofrance_bra is None and bra_key is not None:
            meteofrance_bra = MeteoFranceBRACollector(bra_key)
        self.meteofrance_bra = meteofrance_bra
        # The moored buoys of Météo-France (DPObs v2) need the same key: without it ``/v1/sea/buoys`` says ``not_configured``.
        buoys_key, buoys_problem = meteofrance_buoys_key_from_env()
        if buoys_problem is not None:
            log.warning(buoys_problem)
        self.meteofrance_buoys_off_reason = "no Météo-France API key: set VIGIE_METEOFRANCE_API_KEY (portail-api.meteofrance.fr, DPObs v2)"
        if meteofrance_buoys is None and buoys_key is not None:
            meteofrance_buoys = MeteoFranceBuoysCollector(buoys_key)
        self.meteofrance_buoys = meteofrance_buoys
        # Météo-France PIAF rain through a vigie-meteo gateway: without ``VIGIE_METEO_GATEWAY_URL`` the rain of the next hour
        # stays Open-Meteo's everywhere.
        gateway_url, gateway_problem = meteo_gateway_url_from_env()
        if gateway_problem is not None:
            log.warning(gateway_problem)
        self.meteo_gateway_off_reason = "no vigie-meteo gateway: set VIGIE_METEO_GATEWAY_URL (Météo-France PIAF rain over France)"
        if meteo_gateway is None and gateway_url is not None:
            meteo_gateway = MeteoGatewayRainCollector(
                gateway_url, grid_deg=grid_step_from_env("VIGIE_GRID_RAIN_NOWCAST_DEG", DEFAULT_RAIN_NOWCAST_GRID_DEG)
            )
        self.meteo_gateway = meteo_gateway
        # The weather of France (current conditions, rain, 4 days) from the Météo-France models behind the same gateway, with
        # the UV index of Météo-France's PHEALTH model: without the gateway, or switched off by ``VIGIE_METEO_GATEWAY_WEATHER=0``,
        # Open-Meteo's public API gives it, as before.
        self.meteofrance_weather_off_reason = (
            "no vigie-meteo gateway: set VIGIE_METEO_GATEWAY_URL (Météo-France AROME / ARPEGE weather over France), "
            "and not VIGIE_METEO_GATEWAY_WEATHER=0"
        )
        if meteofrance_weather is None and gateway_url is not None and meteo_weather_enabled_from_env():
            meteofrance_weather = MeteoFranceWeatherCollector(gateway_url, grid_deg=self.open_meteo.grid_deg)
        self.meteofrance_weather = meteofrance_weather
        if meteofrance_weather is not None and (
            self.rain_mean is not None or self.temperature_mean is not None or self.winds_of_models is not None
        ):
            meteofrance_weather.with_later_hours = True
        # The wind of the beaches is that of the weather of the same place (ADR 0152): ``VIGIE_SURF_WIND_METEOFRANCE=0`` leaves it to Open-Meteo.
        if meteofrance_weather is not None and beach_wind_enabled():
            self.surf.near_wind = BeachWind(
                meteofrance_weather,
                self.open_meteo,
                self.winds_of_models,
                tells_direction=self.tells_wind_direction,
                tells_gusts=self.tells_gusts,
            )
        uv_key, uv_problem = meteofrance_uv_key_from_env()
        if uv_problem is not None:
            log.warning(uv_problem)
        self.meteofrance_uv_off_reason = "no Météo-France API key: set VIGIE_METEOFRANCE_API_KEY (portail-api.meteofrance.fr, PaquetENVIRONNEMENT)"
        if meteofrance_uv is None and uv_key is not None:
            meteofrance_uv = MeteoFranceUvCollector(uv_key)
        self.meteofrance_uv = meteofrance_uv
        # The forecast wind of the map (AROME, ARPEGE), read from the WCS of the portal with the same key.
        wind_key, wind_problem = wind_field_key_from_env()
        if wind_problem is not None:
            log.warning(wind_problem)
        self.meteofrance_wind_field_off_reason = (
            "no Météo-France API key: set VIGIE_METEOFRANCE_API_KEY (portail-api.meteofrance.fr, AROME and ARPEGE), and not VIGIE_WIND_FIELD=0"
        )
        map_images_dir = map_images_dir_from_env()  # the images of the wind and rain maps kept across a restart (map_image_store.py)
        # When the portal fails, the AROME grid of the wind, rain and cloud maps is read from the packages of data.gouv.fr (ADR 0070):
        # one reader for the three, so that a file is walked once.
        arome_packages = AromePackages() if second_way_on() else None

        def second_way() -> Optional[SecondWay]:
            return SecondWay(arome_packages) if arome_packages is not None else None

        if meteofrance_wind_field is None and wind_key is not None:
            meteofrance_wind_field = MeteoFranceWindFieldCollector(
                wind_key, store=MapImageStore(map_images_dir, "wind") if map_images_dir is not None else None, second_way=second_way()
            )
        self.meteofrance_wind_field = meteofrance_wind_field
        # The forecast rain of the map (AROME, ARPEGE _PT1H), read from the WCS of the portal with the same key.
        rain_key, rain_problem = rain_field_key_from_env()
        if rain_problem is not None:
            log.warning(rain_problem)
        self.meteofrance_rain_field_off_reason = (
            "no Météo-France API key: set VIGIE_METEOFRANCE_API_KEY (portail-api.meteofrance.fr, AROME and ARPEGE), and not VIGIE_RAIN_FIELD=0"
        )
        if meteofrance_rain_field is None and rain_key is not None:
            meteofrance_rain_field = MeteoFranceRainFieldCollector(
                rain_key, store=MapImageStore(map_images_dir, "rain") if map_images_dir is not None else None, second_way=second_way()
            )
        self.meteofrance_rain_field = meteofrance_rain_field
        # The forecast clouds of the map (AROME low, medium and high cloud cover, ADR 0062), read from the WCS of the portal with the same key.
        cloud_key, cloud_problem = cloud_field_key_from_env()
        if cloud_problem is not None:
            log.warning(cloud_problem)
        self.meteofrance_cloud_field_off_reason = (
            "no Météo-France API key: set VIGIE_METEOFRANCE_API_KEY (portail-api.meteofrance.fr, AROME), and not VIGIE_CLOUD_FIELD=0"
        )
        if meteofrance_cloud_field is None and cloud_key is not None:
            meteofrance_cloud_field = MeteoFranceCloudFieldCollector(
                cloud_key, store=MapImageStore(map_images_dir, "cloud") if map_images_dir is not None else None, second_way=second_way()
            )
        self.meteofrance_cloud_field = meteofrance_cloud_field
        # The rain every 15 minutes up to 6 hours (AROME-PI, ADR 0062): from the gateway's grid when there is a gateway, else (or when it
        # cannot give it) from the WCS of the portal with the same key.
        nowcast_key, nowcast_problem = nowcast_key_from_env()
        if nowcast_problem is not None:
            log.warning(nowcast_problem)
        self.meteofrance_rain_nowcast_off_reason = (
            "no Météo-France API key: set VIGIE_METEOFRANCE_API_KEY (portail-api.meteofrance.fr, AROME-PI), and not VIGIE_RAIN_NOWCAST=0 or VIGIE_RAIN_FIELD=0"
        )
        if meteofrance_rain_nowcast is None and nowcast_key is not None:
            meteofrance_rain_nowcast = MeteoFranceRainNowcastCollector(
                nowcast_key,
                store=MapImageStore(map_images_dir, "rainpi") if map_images_dir is not None else None,
                gateway_url=gateway_url,
            )
        self.meteofrance_rain_nowcast = meteofrance_rain_nowcast
        # The lightning AROME forecasts around a point (``storms`` of ``/v1/point``, ADR 0055), read from the WCS of the portal with the same key.
        storms_key, storms_problem = storms_key_from_env()
        if storms_problem is not None:
            log.warning(storms_problem)
        self.meteofrance_lightning_off_reason = (
            "no Météo-France API key: set VIGIE_METEOFRANCE_API_KEY (portail-api.meteofrance.fr, AROME), and not VIGIE_STORMS=0"
        )
        if meteofrance_lightning is None and storms_key is not None:
            meteofrance_lightning = MeteoFranceLightningCollector(storms_key)
        self.meteofrance_lightning = meteofrance_lightning
        # The weather of a fixed list of towns, read in batches from instances of our own once an hour (ADR 0052): the gateway over
        # France (when its weather is on) and the self-hosted Open-Meteo elsewhere, never the public API.
        self.towns_weather = TownsWeatherService(
            load_towns(),
            self.open_meteo.grid_deg,
            gateway_url if meteo_weather_enabled_from_env() else None,
            self_hosted_forecast_url(),
            store_path=map_images_dir / "towns-weather.json" if map_images_dir is not None else None,
        )
        # Global observed satellite precipitation tiles (NASA GIBS GPM IMERG 30-min, keyless, CC0 / US Public Domain).
        self.nasa_gibs_imerg_off_reason = (
            "turned off with VIGIE_OBSERVED_RAIN=0 (NASA GIBS GPM IMERG global observed precipitation)"
        )
        if nasa_gibs_imerg is None and observed_rain_enabled():
            nasa_gibs_imerg = NasaGibsImergCollector()
        self.nasa_gibs_imerg = nasa_gibs_imerg
        # The weather of the overseas territories from AROME-OM, read by the same gateway (windows around the islands).
        self.meteofrance_overseas_off_reason = (
            "no vigie-meteo gateway: set VIGIE_METEO_GATEWAY_URL (Météo-France AROME-OM weather of the overseas territories), "
            "and not VIGIE_METEO_GATEWAY_OVERSEAS=0"
        )
        if meteofrance_overseas is None and gateway_url is not None and meteo_overseas_enabled_from_env():
            meteofrance_overseas = MeteoFranceOverseasCollector(gateway_url, grid_deg=self.open_meteo.grid_deg)
        self.meteofrance_overseas = meteofrance_overseas
        # The rain of the next half hour in Martinique and Guadeloupe: Météo-France's radar extended by the same gateway (ADR 0050).
        self.radar_half_hour_off_reason = (
            "no vigie-meteo gateway: set VIGIE_METEO_GATEWAY_URL (Météo-France radar extended by Vigie, rain of the next half hour "
            "in the Antilles), and not VIGIE_METEO_GATEWAY_OVERSEAS=0"
        )
        if radar_half_hour is None and gateway_url is not None and meteo_overseas_enabled_from_env():
            radar_half_hour = RadarHalfHourCollector(
                gateway_url, grid_deg=grid_step_from_env("VIGIE_GRID_RAIN_NOWCAST_DEG", DEFAULT_RAIN_NOWCAST_GRID_DEG)
            )
        self.radar_half_hour = radar_half_hour
        # The radar mosaic of Météo-France (rain measured over metropolitan France), tiles drawn by the same gateway.
        self.meteofrance_radar_off_reason = "no vigie-meteo gateway: set VIGIE_METEO_GATEWAY_URL (Météo-France radar mosaic over France)"
        if meteofrance_radar is None and gateway_url is not None:
            meteofrance_radar = MeteoFranceRadarCollector(gateway_url)
        self.meteofrance_radar = meteofrance_radar
        # Hail, gusts, reduced visibility and type of precipitation of the next hours (Météo-France AROME-PI), from the same gateway.
        self.meteofrance_shortterm_off_reason = "no vigie-meteo gateway: set VIGIE_METEO_GATEWAY_URL (Météo-France AROME-PI short-term forecast over France)"
        if meteofrance_shortterm is None and gateway_url is not None:
            meteofrance_shortterm = MeteoFranceShortTermCollector(gateway_url)
        self.meteofrance_shortterm = meteofrance_shortterm
        # Probabilities of rain, snow, gusts, hail and storm (Météo-France PE-AROME and PE-ARPEGE ensembles), from the same gateway.
        self.meteofrance_ensemble_off_reason = "no vigie-meteo gateway: set VIGIE_METEO_GATEWAY_URL (Météo-France ensemble probabilities over France)"
        if meteofrance_ensemble is None and gateway_url is not None:
            meteofrance_ensemble = MeteoFranceEnsembleCollector(gateway_url)
        self.meteofrance_ensemble = meteofrance_ensemble
        # The days a station measured (DPClim) and the forest fire danger (Météo des forêts), from the same gateway: they feed
        # `GET /v1/climate/recent` and `GET /v1/forest-fire`, not `GET /v1/point`.
        self.meteofrance_station_daily_off_reason = "no vigie-meteo gateway: set VIGIE_METEO_GATEWAY_URL (Météo-France daily measures of the stations)"
        if meteofrance_station_daily is None and gateway_url is not None:
            meteofrance_station_daily = MeteoFranceStationDailyCollector(gateway_url)
        self.meteofrance_station_daily = meteofrance_station_daily
        self.meteofrance_forests_off_reason = "no vigie-meteo gateway: set VIGIE_METEO_GATEWAY_URL (Météo-France forest fire danger)"
        if meteofrance_forests is None and gateway_url is not None:
            meteofrance_forests = MeteoFranceForestsCollector(gateway_url)
        self.meteofrance_forests = meteofrance_forests
        # The snow on the ground (ADR 0053): two open files of Météo-France on data.gouv.fr, no key, no gateway. They feed
        # `GET /v1/snow/depth` only, and are asked when a client asks.
        self.meteofrance_snow_model = meteofrance_snow_model or MeteoFranceSnowModelCollector()
        self.meteofrance_nivo = meteofrance_nivo or MeteoFranceNivoCollector()
        self.meteofrance_snow_posts = meteofrance_snow_posts or MeteoFranceSnowPostsCollector()
        # The moisture of the soil (Météo-France SIM2) and the pollen index of the communes (Atmo France), ADR 0058: two national files
        # without a key, read whole and kept; they feed `GET /v1/soil-moisture` and `GET /v1/pollen-index` only, asked when a client asks.
        self.meteofrance_sim = meteofrance_sim or MeteoFranceSimCollector()
        self.atmo_pollen = atmo_pollen or AtmoPollenCollector()
        # The gases of the stranded sargassum of Martinique (Madininair), ADR 0060: one small daily bulletin without a key, asked when a client
        # asks `GET /v1/sargassum/gases`.
        self.madininair_sargassum = madininair_sargassum or MadininairSargassumCollector()
        # The known risks of a place (Géorisques) and the rivers and groundwater near it (Hub'Eau), ADR 0057: no key, asked when a
        # client asks (`GET /v1/risks/place`, `GET /v1/water/levels`).
        self.georisques = georisques or GeorisquesCollector()
        # The ASNR's notices of incidents in the nuclear installations (ADR 0079): one RSS feed without a key, asked when a client asks
        # (`GET /v1/nuclear/notices`). Not a hazard: it never enters the hazards, the frame or the alerts.
        self.asnr_nuclear = asnr_nuclear or AsnrNuclearNoticesCollector()
        self.hubeau_hydrometry = hubeau_hydrometry or HubEauHydrometryCollector()
        self.hubeau_piezometry = hubeau_piezometry or HubEauPiezometryCollector()
        self.vigicrues = vigicrues or VigicruesCollector()
        self.vigieau = vigieau or VigiEauCollector()
        # The cells of the coast read without a zone, with the answer of their node they were read with (``_drought_at_node``).
        self._cells_in_no_zone: dict[tuple[float, float, float], VigiEauZonesResult] = {}
        self.slf_avalanche = slf_avalanche or SLFAvalancheCollector()
        self.euregio_avalanche = euregio_avalanche or EuregioAvalancheCollector()
        # NVE's avalanche warnings for Norway: one request for every region, asked when a client asks for a point in one of them.
        self.nve_avalanche = nve_avalanche or NVEAvalancheCollector()
        self.nhc = nhc or NHCCollector()
        self.jtwc = jtwc or JTWCCollector()
        self.tsunami = tsunami or TsunamiCollector()
        self.swic = swic or SwicCollector()
        self.swic_registry = swic_registry or SwicRegistryCollector()
        # The travel advice of five foreign ministries (read when asked for, and kept fresh by the scheduler).
        self.travel_gb = travel_gb or FCDOTravelCollector()
        self.travel_us = travel_us or USTravelCollector()
        self.travel_ca = travel_ca or CanadaTravelCollector()
        self.travel_au = travel_au or SmartravellerCollector()
        # Smartraveller is off unless VIGIE_ENABLE_SMARTRAVELLER turns it on (see ``smartraveller_enabled_from_env``).
        self.smartraveller_enabled = (
            smartraveller_enabled_from_env() if smartraveller_enabled is None else smartraveller_enabled
        )
        self.travel_nl = travel_nl or NetherlandsTravelCollector()
        # The ECDC's publications on communicable disease threats, for the travel pages.
        self.health_ecdc = health_ecdc or ECDCHealthCollector()
        # The CDC's Travel Health Notices (title, level, date and link only), next to them.
        self.health_cdc = health_cdc or CDCNoticesCollector()
        # NASA FIRMS (active fires) is read from its static files, which need no key, unless ``VIGIE_ENABLE_FIRMS=0`` (or no collector is
        # given): then there is no collector, ``GET /v1/health`` lists the source as disabled and the fire routes say so. An optional
        # ``VIGIE_FIRMS_MAP_KEY`` lets a source whose file could not be read be read from the area API.
        firms_settings = load_firms_settings()
        if firms_settings.key_problem is not None:
            log.warning(firms_settings.key_problem)
        if firms is None and firms_settings.enabled:
            firms = FIRMSCollector(firms_settings.key, firms_settings.sources, firms_settings.refresh_s, firms_settings.window_hours)
        self.firms = firms
        self.fires = FireService(self.firms, None if self.firms is not None else firms_settings.off_reason)
        # The collectors built outside the aggregator and given to it with ``attach`` (the fresh snow of the ski areas, the
        # pre-alert pilot's ECMWF reader): listed by ``get_all_collectors`` like the others.
        self._attached: list[Any] = []
        self._attached_off: list[dict[str, str]] = []  # the sources of those built outside that are off here (``attach_off``)
        share_budgets(self.get_all_collectors())  # the four Open-Meteo APIs share one quota

        self.storage = storage or SQLiteWALStorage(db_path=db_path)
        # The FCDO pages read one by one survive a restart, in the same database (a storage without a file keeps none).
        db_file = getattr(self.storage, "db_path", None)
        travel_store = TravelStore(db_file) if db_file is not None else None
        if self.travel_gb.store is None:
            self.travel_gb.store = travel_store
        # The last answer of the warnings, avalanches, cyclones and other sources of ``KEPT_MAX_AGE_S`` survives a restart, in the
        # database of the moment, to be served stale when their provider is down at the start (ADR 0099; off with
        # ``VIGIE_KEPT_ANSWERS=0``).
        self.kept_answers = attach_kept_answers(self.get_all_collectors(), lambda: getattr(self.storage, "db_path", None))
        self.monitored_zones: list[dict[str, Any]] = [
            z.model_dump() for z in self.storage.list_zones()
        ]
        # The fused hazards of the last reading and what they were made from (see ``collect_hazards_with_status``).
        self._hazard_memo: Optional[_HazardMemo] = None
        # Per hazard source whose alerts end with their notice: the answer, the alerts of it that ended, and the list without them.
        self._in_force_memo: dict[str, tuple[list[HazardAlert], tuple[int, ...], list[HazardAlert]]] = {}
        # Per hazard source served stale: the list it handed back, and its copies marked stale (``_stale_reports``).
        self._stale_reports_of: dict[str, tuple[list[Any], list[Any]]] = {}
        # The watched points and the runs of readings are read from the database once per storage (see the properties below).
        self._watched: list[WatchedPoint] = []
        self._watched_storage: Optional[SQLiteWALStorage] = None
        self._reads: Optional[SourceReads] = None
        self._reads_storage: Optional[SQLiteWALStorage] = None
        self._reads_lock = threading.Lock()
        self.simulation_active: bool = False
        self.active_scenario: SimulationScenario = SimulationScenario.CLEAR
        self.simulated_hazards: list[HazardAlert] = []
        self.last_weather_fallback_used: bool = False
        # Every official warning a source lists is archived (``GET /v1/vigilances/archive``), in the database of the moment.
        self.vigilance_archive = VigilanceArchive(lambda: self.storage)
        # The clouds Meteosat sees now (ADR 0134): set by the application when ``VIGIE_CLOUD_IMAGE`` is on.
        self.cloud_image: Optional[CloudImageReader] = None
        # What each source did, hour by hour, written every 5 minutes (``GET /v1/providers/month``, ADR 0069).
        self.provider_history = ProviderHistory(lambda: self.storage, self.get_listed_collectors)
        # What each call budget spent, put back after a restart: the providers go on counting (ADR 0138).
        self.budget_memory = BudgetMemory(lambda: self.storage, self.get_all_collectors)
        # The surf forecasts the API reads are kept, with their issue time, to measure their error (no request of its own).
        self.surf_archive = SurfForecastArchive(lambda: self.storage)
        self.events_answers = EventsAnswers()  # GET /v1/events, serialized, kept while nothing it was made from changed
        # GET /v1/snapshot and GET /v1/geojson/hazards, the same way (the scheduler keeps the ones asked for ready, every cycle).
        self.ready_answers = EventsAnswers()
        self._snapshots: dict[tuple[Any, ...], SnapshotResponse] = {}  # the snapshot behind each kept answer (the scheduler's diff)
        self.surf.on_fetched = self.surf_archive.record
        # The official warnings (MeteoAlarm, the national services, the NWS): the NWS answer is the hazards' own, no
        # request of its own.
        self.vigilances = VigilanceService(
            meteoalarm=self.meteoalarm,
            meteoalarm_cap=self.meteoalarm_cap,
            noaa_nws=self.noaa_nws,
            countries=countries or default_countries(),
            geometries=geometries or default_geometries(),
            watched_zones=lambda: self.monitored_zones,
            dwd=self.dwd,
            eccc=self.eccc,
            metservice=self.metservice if self.metservice_enabled else None,
            knmi=self.knmi,
            smhi=self.smhi,
            geosphere=self.geosphere,
            meteofrance=self.meteofrance,
            meteofrance_overseas=self.meteofrance_overseas_vigilance,
            vigicrues=self.vigicrues,
            tsunami=self.tsunami,
            swic=self.swic if self.wmo_sources != "off" else None,
            swic_registry=self.swic_registry if self.wmo_sources != "off" else None,
            swic_mode=self.wmo_sources,
            archive=self.vigilance_archive,
        )
        # The travel advice: every ministry's level for each country, one country's texts, and the archive of the versions.
        ministries: dict[str, BaseCollector[Any]] = {"gb": self.travel_gb, "us": self.travel_us, "ca": self.travel_ca}
        if self.smartraveller_enabled:
            ministries["au"] = self.travel_au
        ministries["nl"] = self.travel_nl
        self.travel = TravelService(
            ministries,
            countries=self.vigilances.countries,
            store=travel_store,
            health=HealthService(self.health_ecdc, self.vigilances.countries, self.health_cdc),
            off={} if self.smartraveller_enabled else {"au": SMARTRAVELLER_NOT_READ},
        )

    @property
    def place_settings(self) -> PlaceSettings:
        """How far this instance looks for the places near a hazard (one object: the one ``self.places`` uses)."""
        return self.places.settings

    def refresh_zones_from_storage(self) -> list[MonitoredZoneConfig]:
        """Reload the watched zones from SQLite."""
        zones = self.storage.list_zones()
        self.monitored_zones = [z.model_dump() for z in zones]
        return zones

    def list_zones(self) -> list[MonitoredZoneConfig]:
        """Return the active watched zones."""
        return self.refresh_zones_from_storage()

    def upsert_zone(self, req: MonitoredZoneUpsertRequest) -> MonitoredZoneConfig:
        """Create or update a watched zone and refresh the in-memory copy."""
        created = self.storage.upsert_zone(req)
        self.refresh_zones_from_storage()
        return created

    def delete_zone(self, zone_id: str) -> bool:
        """Delete a watched zone and refresh the in-memory copy."""
        deleted = self.storage.delete_zone(zone_id)
        self.refresh_zones_from_storage()
        return deleted

    @property
    def watched_points(self) -> list[WatchedPoint]:
        """The points the user watches (``/v1/watched-points``), read from SQLite again whenever the storage is another one."""
        if self._watched_storage is not self.storage:
            self.refresh_watched_points_from_storage()
        return self._watched

    def refresh_watched_points_from_storage(self) -> list[WatchedPoint]:
        """Reload the watched points from SQLite."""
        self._watched = self.storage.list_watched_points()
        self._watched_storage = self.storage
        return self._watched

    def upsert_watched_point(self, req: WatchedPointUpsertRequest) -> WatchedPoint:
        """Add or update a watched point (``WatchedPointsLimitError`` when a new one would go over the limit)."""
        created = self.storage.upsert_watched_point(req, self.place_settings.watched_points_max)
        self.refresh_watched_points_from_storage()
        return created

    def delete_watched_point(self, point_id: str) -> bool:
        """Delete a watched point and refresh the in-memory copy."""
        deleted = self.storage.delete_watched_point(point_id)
        self.refresh_watched_points_from_storage()
        return deleted

    def hazard_collectors(self) -> list[Any]:
        """The collectors of the hazards, in the order ``collect_hazards_with_status`` reads them."""
        seismic = [self.usgs, self.emsc, *([self.emsc_regional] if self.emsc_regional_enabled else [])]  # the regional one after the world one: a merge keeps the first title
        return [*seismic, self.gdacs, self.noaa_nws, self.volcano, self.nhc, self.jtwc, self.tsunami]

    def source_reads(self) -> SourceReads:
        """What the API knows of the readings of the hazard sources (the runs are loaded from SQLite once per storage)."""
        with self._reads_lock:
            if self._reads is None or self._reads_storage is not self.storage:
                try:
                    runs = self.storage.load_source_runs()
                except Exception:
                    runs = {}
                reads = SourceReads(runs, self.place_settings.quiet_max_gap_s)
                self._reads_storage = self.storage
                self._reads = reads
            return self._reads

    def _note_source_reads(self, collectors: list[Any], results: list[Any]) -> None:
        """Note which hazard sources answered this time. An answer counts only if it is not a stale one served after a failure."""
        answered = {
            c.provider_id: isinstance(res, list) and not _served_stale(c)
            for c, res in zip(collectors, results, strict=True)
        }
        reads = self.source_reads()
        now_utc = int(clock.wall())
        reads.record(answered, now_utc)
        if reads.dirty(now_utc):
            try:
                self.storage.save_source_runs(reads.runs)
            except Exception:
                pass  # the runs stay in memory; the next reading writes them
            reads.persisted(now_utc)

    async def _note_source_reads_async(self, collectors: list[Any], results: list[Any]) -> None:
        """Async variant of ``_note_source_reads`` that offloads SQLite reads and writes off the event loop."""
        answered = {
            c.provider_id: isinstance(res, list) and not _served_stale(c)
            for c, res in zip(collectors, results, strict=True)
        }
        if self._reads is not None and self._reads_storage is self.storage:
            reads = self._reads
        else:
            reads = await clock.run_blocking(self.source_reads)
        now_utc = int(clock.wall())
        reads.record(answered, now_utc)
        if reads.dirty(now_utc):
            try:
                await clock.run_blocking(self.storage.save_source_runs, dict(reads.runs))
            except Exception:
                pass  # the runs stay in memory; the next reading writes them
            reads.persisted(now_utc)

    def get_history(
        self,
        category: Optional[HazardCategory] = None,
        min_severity: Optional[SeverityLevel] = None,
        limit: int = 50,
    ) -> HistoryResponse:
        """Return the filtered hazard history from SQLite."""
        items = self.storage.query_history(category=category, min_severity=min_severity, limit=limit)
        return HistoryResponse(count=len(items), items=items, disclaimer=fires_disclaimer_for(items))

    def get_all_collectors(self) -> list[Any]:
        """Return the ordered list of every managed collector (without RainViewer when it is turned off)."""
        collectors: list[Any] = [
            self.usgs,
            self.emsc,
            self.emsc_regional,
            self.gdacs,
            self.noaa_nws,
            self.volcano,
            self.open_meteo,
            self.met_norway,
            self.rainviewer,
            self.marine,
            self.surf,
            self.refmar,
            self.kartverket_tides,
            self.coops_tides,
            self.flood,
            self.eclipse_clouds,
            self.air_quality,
            self.swpc,
            self.swpc_ovation,
            self.swpc_kp_forecast,
            self.swpc_solar_wind,
            self.swpc_alerts,
            self.meteoalarm,
            self.meteoalarm_cap,
            self.dwd,
            self.eccc,
            self.metservice,
            self.smhi,
            self.geosphere,
            self.vigicrues,
            self.vigieau,
            self.slf_avalanche,
            self.euregio_avalanche,
            self.nve_avalanche,
            self.nhc,
            self.jtwc,
            self.tsunami,
            self.swic,
            self.swic_registry,
            self.travel_gb,
            self.travel_us,
            self.travel_ca,
            self.travel_au,
            self.travel_nl,
            self.health_ecdc,
            self.health_cdc,
        ]
        off = [
            c
            for c, enabled in (
                (self.emsc_regional, self.emsc_regional_enabled),
                (self.rainviewer, self.rainviewer_enabled),
                (self.metservice, self.metservice_enabled),
                (self.travel_au, self.smartraveller_enabled),
                (self.swic, self.wmo_sources != "off"),
                (self.swic_registry, self.wmo_sources != "off"),
            )
            if not enabled
        ]
        if self.firms is not None:
            collectors.append(self.firms)
        if self.candhis is not None:
            collectors.append(self.candhis)
        if self.knmi is not None:
            collectors.append(self.knmi)
        collectors.append(self.ndbc)
        if self.meteofrance is not None:
            collectors.append(self.meteofrance)
        if self.meteofrance_overseas_vigilance is not None:
            collectors.append(self.meteofrance_overseas_vigilance)
        if self.meteofrance_obs is not None:
            collectors.append(self.meteofrance_obs)
        collectors.extend(self.station_networks.values())
        collectors.extend(self.sea_level_networks.values())
        if self.meteofrance_bra is not None:
            collectors.append(self.meteofrance_bra)
        if self.meteofrance_buoys is not None:
            collectors.append(self.meteofrance_buoys)
        if self.meteo_gateway is not None:
            collectors.append(self.meteo_gateway)
        if self.meteofrance_weather is not None:
            collectors.append(self.meteofrance_weather)
        if self.meteofrance_uv is not None:
            collectors.append(self.meteofrance_uv)
        if self.meteofrance_wind_field is not None:
            collectors.append(self.meteofrance_wind_field)
        if self.meteofrance_rain_field is not None:
            collectors.append(self.meteofrance_rain_field)
        if self.meteofrance_cloud_field is not None:
            collectors.append(self.meteofrance_cloud_field)
        if self.meteofrance_rain_nowcast is not None:
            collectors.append(self.meteofrance_rain_nowcast)
        if self.meteofrance_lightning is not None:
            collectors.append(self.meteofrance_lightning)
        if self.nasa_gibs_imerg is not None:
            collectors.append(self.nasa_gibs_imerg)
        if self.meteofrance_radar is not None:
            collectors.append(self.meteofrance_radar)
        if self.meteofrance_shortterm is not None:
            collectors.append(self.meteofrance_shortterm)
        if self.meteofrance_overseas is not None:
            collectors.append(self.meteofrance_overseas)
        if self.radar_half_hour is not None:
            collectors.append(self.radar_half_hour)
        if self.meteofrance_ensemble is not None:
            collectors.append(self.meteofrance_ensemble)
        if self.meteofrance_station_daily is not None:
            collectors.append(self.meteofrance_station_daily)
        if self.meteofrance_forests is not None:
            collectors.append(self.meteofrance_forests)
        collectors.append(self.meteofrance_snow_model)
        collectors.append(self.meteofrance_nivo)
        collectors.append(self.meteofrance_snow_posts)
        collectors.append(self.meteofrance_sim)
        collectors.append(self.atmo_pollen)
        collectors.append(self.madininair_sargassum)
        collectors.append(self.georisques)
        collectors.append(self.asnr_nuclear)
        collectors.append(self.hubeau_hydrometry)
        collectors.append(self.hubeau_piezometry)
        if self.towns_weather.collector is not None:
            collectors.append(self.towns_weather.collector)
        collectors.extend(self._attached)
        return [c for c in collectors if c not in off]

    def attach(self, collector: Optional[Any]) -> None:
        """List a collector built outside the aggregator with the others, so that ``GET /v1/health``, ``GET /v1/providers``, the
        metrics and the hourly history of the sources (ADR 0069) count it too. ``None`` (a source this instance does not run) is
        ignored; a collector of a provider already attached takes its place (one entry a provider). A collector whose quota is
        shared with others spends from their budget, as if it had been built with them."""
        if collector is None:
            return
        provider_id = getattr(collector, "provider_id", None)
        self._attached = [c for c in self._attached if c is not collector and getattr(c, "provider_id", None) != provider_id]
        self._attached.append(collector)
        self._attached_off = [off for off in self._attached_off if off["provider_id"] != provider_id]
        share_budgets(self.get_all_collectors())  # the collectors built first keep theirs: the one attached joins it

    def attach_off(self, off: dict[str, str]) -> None:
        """List in ``disabled_sources`` a source built outside the aggregator that is off on this instance (``provider_id``, ``name``,
        ``domain``, ``reason``): one entry a provider, and a collector attached for it before is no longer listed."""
        provider_id = off["provider_id"]
        self._attached = [c for c in self._attached if getattr(c, "provider_id", None) != provider_id]
        self._attached_off = [entry for entry in self._attached_off if entry["provider_id"] != provider_id]
        self._attached_off.append(dict(off))

    async def aclose(self) -> None:
        """Close the HTTP clients the collectors keep (when the server stops); one that fails to close does not stop the others."""
        for collector in self.get_all_collectors():
            aclose = getattr(collector, "aclose", None)
            if aclose is None:
                continue
            try:
                await aclose()
            except Exception:  # the server is stopping: nothing left to protect
                log.debug("closing the client of %s failed", getattr(collector, "provider_id", collector), exc_info=True)
        self.vigilance_archive.stop()
        close = getattr(self.storage, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                log.debug("closing the storage failed", exc_info=True)

    def disabled_sources(self) -> list[dict[str, str]]:
        """The optional sources that are off on this instance and why (``GET /v1/health``); a source that is off is not in the providers."""
        off: list[dict[str, str]] = []
        if self.firms is None:
            off.append(
                {
                    "provider_id": "nasa_firms",
                    "name": "NASA FIRMS (active fires)",
                    "domain": "fires",
                    "reason": self.fires.off_reason,
                }
            )
        if self.candhis is None:
            off.append(
                {
                    "provider_id": "candhis_tr",
                    "name": "CANDHIS wave buoys (Cerema)",
                    "domain": "marine",
                    "reason": self.candhis_off_reason,
                }
            )
        if self.knmi is None:
            off.append(
                {
                    "provider_id": "knmi_warnings",
                    "name": "KNMI public weather warnings",
                    "domain": "warnings",
                    "reason": "no KNMI key: set VIGIE_KNMI_API_KEY (a key of the Open Data API of the KNMI Data Platform); MeteoAlarm answers for the Netherlands",
                }
            )
        if self.meteofrance is None:
            off.append(
                {
                    "provider_id": "meteofrance_vigilance",
                    "name": "Météo-France Vigilance (DPVigilance v1)",
                    "domain": "vigilance",
                    "reason": self.meteofrance_off_reason,
                }
            )
        if self.meteofrance_overseas_vigilance is None:
            off.append(
                {
                    "provider_id": "meteofrance_vigilance_overseas",
                    "name": "Météo-France Vigilance outre-mer (DPVigilance v1)",
                    "domain": "vigilance",
                    "reason": self.meteofrance_overseas_vigilance_off_reason,
                }
            )
        if self.meteofrance_obs is None:
            off.append(
                {
                    "provider_id": "meteofrance_obs",
                    "name": "Météo-France 6-minute observations (DPPaquetObs)",
                    "domain": "weather",
                    "reason": self.meteofrance_obs_off_reason,
                }
            )
        for key in station_registry.FACTORIES:
            if key not in self.station_networks:
                off.append(
                    {
                        "provider_id": key,
                        "name": station_registry.NAMES[key],
                        "domain": "weather",
                        "reason": station_registry.off_reason(key),
                    }
                )
        for key in sea_level_registry.FACTORIES:
            if key not in self.sea_level_networks:
                off.append(
                    {
                        "provider_id": key,
                        "name": sea_level_registry.NAMES[key],
                        "domain": "tides",
                        "reason": sea_level_registry.off_reason(key),
                    }
                )
        if self.meteofrance_bra is None:
            off.append(
                {
                    "provider_id": "meteofrance_bra",
                    "name": "Météo-France BRA avalanche bulletins (DPBRA)",
                    "domain": "avalanches",
                    "reason": self.meteofrance_bra_off_reason,
                }
            )
        if self.meteofrance_buoys is None:
            off.append(
                {
                    "provider_id": "meteofrance_buoys",
                    "name": "Météo-France moored buoys (DPObs v2)",
                    "domain": "marine",
                    "reason": self.meteofrance_buoys_off_reason,
                }
            )
        if self.meteo_gateway is None:
            off.append(
                {
                    "provider_id": "meteofrance_piaf",
                    "name": "Météo-France PIAF rain (vigie-meteo gateway)",
                    "domain": "weather",
                    "reason": self.meteo_gateway_off_reason,
                }
            )
        if self.meteofrance_weather is None:
            off.append(
                {
                    "provider_id": "meteofrance_weather",
                    "name": "Météo-France AROME / ARPEGE weather (vigie-meteo gateway)",
                    "domain": "weather",
                    "reason": self.meteofrance_weather_off_reason,
                }
            )
        if self.meteofrance_uv is None:
            off.append(
                {
                    "provider_id": "meteofrance_uv",
                    "name": "Météo-France daily UV index (PHEALTH, DPPaquetENVIRONNEMENT)",
                    "domain": "weather",
                    "reason": self.meteofrance_uv_off_reason,
                }
            )
        if self.meteofrance_wind_field is None:
            off.append(
                {
                    "provider_id": "meteofrance_wind_field",
                    "name": "Météo-France AROME / ARPEGE wind at 10 m (forecast map)",
                    "domain": "weather",
                    "reason": self.meteofrance_wind_field_off_reason,
                }
            )
        if self.meteofrance_rain_field is None:
            off.append(
                {
                    "provider_id": "meteofrance_rain_field",
                    "name": "Météo-France AROME / ARPEGE precipitation (forecast map)",
                    "domain": "weather",
                    "reason": self.meteofrance_rain_field_off_reason,
                }
            )
        if self.meteofrance_cloud_field is None:
            off.append(
                {
                    "provider_id": "meteofrance_cloud_field",
                    "name": "Météo-France AROME low, medium and high cloud cover (forecast map)",
                    "domain": "weather",
                    "reason": self.meteofrance_cloud_field_off_reason,
                }
            )
        if self.meteofrance_rain_nowcast is None:
            off.append(
                {
                    "provider_id": "meteofrance_rain_nowcast",
                    "name": "Météo-France AROME-PI precipitation every 15 minutes (forecast map)",
                    "domain": "weather",
                    "reason": self.meteofrance_rain_nowcast_off_reason,
                }
            )
        if self.meteofrance_lightning is None:
            off.append(
                {
                    "provider_id": "meteofrance_lightning",
                    "name": "Météo-France AROME lightning (forecast)",
                    "domain": "weather",
                    "reason": self.meteofrance_lightning_off_reason,
                }
            )
        if self.nasa_gibs_imerg is None:
            off.append(
                {
                    "provider_id": "nasa_gibs_imerg",
                    "name": "NASA GIBS GPM IMERG (observed rain)",
                    "domain": "weather",
                    "reason": self.nasa_gibs_imerg_off_reason,
                }
            )
        if self.meteofrance_radar is None:
            off.append(
                {
                    "provider_id": "meteofrance_radar",
                    "name": "Radar mosaics of Météo-France, OPERA and ECCC (vigie-meteo gateway)",
                    "domain": "weather",
                    "reason": self.meteofrance_radar_off_reason,
                }
            )
        if self.meteofrance_overseas is None:
            off.append(
                {
                    "provider_id": "meteofrance_overseas",
                    "name": "Météo-France AROME-OM weather of the overseas territories (vigie-meteo gateway)",
                    "domain": "weather",
                    "reason": self.meteofrance_overseas_off_reason,
                }
            )
        if self.radar_half_hour is None:
            off.append(
                {
                    "provider_id": "meteofrance_radar_nowcast",
                    "name": "Météo-France radar extended by Vigie, rain of the next half hour in the Antilles (vigie-meteo gateway)",
                    "domain": "weather",
                    "reason": self.radar_half_hour_off_reason,
                }
            )
        if self.meteofrance_shortterm is None:
            off.append(
                {
                    "provider_id": "meteofrance_shortterm",
                    "name": "Météo-France AROME-PI short-term forecast (vigie-meteo gateway)",
                    "domain": "weather",
                    "reason": self.meteofrance_shortterm_off_reason,
                }
            )
        if self.meteofrance_ensemble is None:
            off.append(
                {
                    "provider_id": "meteofrance_ensemble",
                    "name": "Météo-France ensemble forecasts PE-AROME and PE-ARPEGE (vigie-meteo gateway)",
                    "domain": "weather",
                    "reason": self.meteofrance_ensemble_off_reason,
                }
            )
        if self.meteofrance_station_daily is None:
            off.append(
                {
                    "provider_id": "meteofrance_station_daily",
                    "name": "Météo-France daily climatological data of the stations (vigie-meteo gateway)",
                    "domain": "weather",
                    "reason": self.meteofrance_station_daily_off_reason,
                }
            )
        if self.meteofrance_forests is None:
            off.append(
                {
                    "provider_id": "meteofrance_forests",
                    "name": "Météo-France forest fire danger, Météo des forêts (vigie-meteo gateway)",
                    "domain": "weather",
                    "reason": self.meteofrance_forests_off_reason,
                }
            )
        if not self.smartraveller_enabled:
            off.append(
                {
                    "provider_id": "travel_au",
                    "name": "Smartraveller travel advice (Australia, DFAT)",
                    "domain": "travel",
                    "reason": SMARTRAVELLER_OFF_REASON,
                }
            )
        if not self.emsc_regional_enabled:
            off.append(
                {
                    "provider_id": "emsc_regional",
                    "name": "EMSC / SeismicPortal (felt earthquakes, Mediterranean)",
                    "domain": "seismic",
                    "reason": "turned off on this instance (VIGIE_ENABLE_EMSC_REGIONAL=0): the earthquakes of magnitude 3 to 4.5 around the Mediterranean are not read",
                }
            )
        off.extend(dict(entry) for entry in self._attached_off)  # the fresh snow of the ski areas, built outside (``attach_off``)
        return off

    def get_listed_collectors(self) -> list[Any]:
        """The collectors of the public lists of the sources (``GET /v1/providers``, ``GET /v1/health``, the hourly history): every
        one but those counted in the metrics only (``BaseCollector.listed``, the reader of the pre-alert pilot)."""
        return [collector for collector in self.get_all_collectors() if getattr(collector, "listed", True)]

    def get_providers_health(self) -> list[ProviderHealth]:
        """Return the detailed health of each collector of the public lists (``get_listed_collectors``)."""
        return [collector.get_health() for collector in self.get_listed_collectors()]

    def is_in_fine_forecast_france(self, lat: float, lon: float) -> bool:
        """Whether ``(lat, lon)`` lies in metropolitan France or Corsica, where the gateway serves AROME France HD (~1.5 km).

        ``CountryIndex.countries_for_point`` matches mainland France, Corsica and French coastal waters/islands. On land borders,
        Natural Earth's simplified French polygon in ``countries.geojson.gz`` can lie up to 0.0404° (4.3 km, ADR 0096) inside the
        IGN border the site uses, plus up to 0.005° for the nearest 0.01° node: a 0.05° margin covers every French border place
        (foreign localities within ~5 km of the French border also lie inside that margin; the site checks its own IGN border).
        """
        if not in_france_box(lat, lon):
            return False
        countries = self.vigilances.countries
        if "FR" in countries.countries_for_point(lat, lon):
            return True
        dist = countries.distance_to_country_deg("FR", lat, lon)
        return dist is not None and dist <= DEFAULT_FORECAST_GRID_DEG

    def validate_forecast_grid(self, lat: float, lon: float, forecast_grid: Optional[float]) -> Optional[float]:
        """Check an explicit ``forecast_grid`` parameter (ADR 0098) and return the grid step for the gateway, or ``None``.

        Raises ``ValueError`` when ``forecast_grid`` is not an allowed grid step, when ``(lat, lon)`` is a raw position rather
        than a node of that grid (ADR 0092), or when ``0.01°`` is asked outside metropolitan France and Corsica.
        """
        if forecast_grid is None:
            return None
        if isinstance(forecast_grid, bool) or forecast_grid not in ALLOWED_FORECAST_GRIDS_DEG:
            allowed = ", ".join(f"{step:g}" for step in ALLOWED_FORECAST_GRIDS_DEG)
            raise ValueError(f"forecast_grid must be one of {allowed}")
        if not is_grid_node(lat, lon, forecast_grid):
            raise ValueError(
                f"With forecast_grid={forecast_grid:g}, lat and lon must be a node of the {forecast_grid:g}° grid, never a raw position (ADR 0092)"
            )
        if forecast_grid == FINE_FORECAST_GRID_DEG and not self.is_in_fine_forecast_france(lat, lon):
            raise ValueError(
                "forecast_grid=0.01 is accepted in metropolitan France and Corsica only; send a 0.05° node elsewhere"
            )
        return FINE_FORECAST_GRID_DEG if forecast_grid == FINE_FORECAST_GRID_DEG else None

    async def fetch_weather_with_fallback(
        self,
        lat: float,
        lon: float,
        utc_offset_s: Optional[int] = None,
        include_hourly: bool = False,
        elevation_m: Optional[int] = None,
        half_hour: bool = True,
        forecast_grid_deg: Optional[float] = None,
    ) -> tuple[Optional[dict[str, Any]], bool]:
        """The weather of a GPS point (``_fetch_weather_sources``), with the rain of the next hour from Météo-France PIAF when
        the gateway is configured and answers for the point (``_with_piaf_rain``), and in Martinique and Guadeloupe the rain of
        the next half hour from Météo-France's radar extended by the gateway (``_with_radar_half_hour``) unless ``half_hour`` is
        false (the zones of ``/v1/dashboard``, whose screens read four quarter-hours of the weather provider)."""
        bundle, fallback_used = await self._fetch_weather_sources(
            lat,
            lon,
            utc_offset_s,
            include_hourly=include_hourly,
            elevation_m=elevation_m,
            forecast_grid_deg=forecast_grid_deg,
        )
        if bundle is not None:
            # The snow of warm air first: it becomes rain, which a dry day does not draw.
            bundle = with_dry_days(without_warm_snow(_without_what_is_over(bundle, utc_offset_s, clock.wall()), utc_offset_s))
        bundle = await self._with_piaf_rain(bundle, lat, lon)
        return (await self._with_radar_half_hour(bundle, lat, lon) if half_hour else bundle), fallback_used

    async def warm_point(self, lat: float, lon: float) -> bool:
        """Read ahead of any client the parts of a place's weather that ``/v1/points`` reads first, into the same cache entries
        (``_fetch_weather_sources``: Météo-France's gateway and Open-Meteo's three parts in France, Open-Meteo's elsewhere); ``True``
        when the weather was read.

        Never from the public Open-Meteo API (``without_public_fallback``) and never from MET Norway: a late instance leaves the
        place cold, and a client who asks for it later pays what it would have paid. No rain of the next hour from PIAF here: it
        is the gateway's own cache, and a client who asks reads it after the weather. The entries read here are held against the
        cap of their caches (``reading_ahead``): the places visitors ask, however many, do not push them out."""
        with without_public_fallback(), reading_ahead():
            if self.meteofrance_weather is not None and in_france_box(lat, lon):
                return await self._france_bundle(lat, lon, include_hourly=True) is not None
            if self.meteofrance_overseas is not None and in_overseas_box(lat, lon):
                return await self._overseas_bundle(lat, lon, include_hourly=True) is not None
            point, _hourly = await asyncio.gather(
                self.open_meteo.fetch_point(lat, lon, allow_stale_on_error=False),
                _or_none(self.open_meteo.fetch_hourly(lat, lon, expired_fallback=False)),
                return_exceptions=True,
            )
            return not isinstance(point, BaseException)

    async def _with_radar_half_hour(self, bundle: Optional[dict[str, Any]], lat: float, lon: float) -> Optional[dict[str, Any]]:
        """``bundle`` with the rain of the next half hour from Météo-France's radar extended by the gateway (``rain_half_hour``,
        six 5-minute rates from the end of the latest image) and its credit; ``bundle`` unchanged outside the islands or when
        the gateway gives no full half hour.

        ``rain_nowcast`` then gives the half hour instead of the rain of the hour of the weather provider (a model there). A
        point with no weather at all stays without weather, as with PIAF."""
        if bundle is None or self.radar_half_hour is None:
            return bundle
        half_hour = await self.radar_half_hour.rain_next_half_hour(lat, lon)
        if half_hour is None:
            return bundle
        out = dict(bundle)
        out["rain_half_hour"] = half_hour
        out["attribution"] = merge_credits(bundle.get("attribution"), credit_text(*RAIN_RADAR_HALF_HOUR))
        return out

    async def _with_piaf_rain(self, bundle: Optional[dict[str, Any]], lat: float, lon: float) -> Optional[dict[str, Any]]:
        """``bundle`` with its rain of the next hour taken from PIAF: the four 15-minute amounts (``rain_next_60m``), their start
        (``rain_next_60m_start_utc``), the twelve 5-minute rates (``rain_rate_5m_mm_h``) and the PIAF credit. ``bundle``
        unchanged when PIAF has no full hour for the point.

        The other values of the bundle (current conditions, daily forecast) keep their provider. A point with no weather at all
        stays without weather: the rain alone is not shown without the current conditions."""
        if bundle is None or self.meteo_gateway is None:
            return bundle
        hour = await self.meteo_gateway.rain_next_hour(lat, lon)
        if hour is None:
            return bundle
        out = dict(bundle)
        out["rain_next_60m"] = quarter_hour_amounts(hour.mm_h)
        out["rain_next_60m_start_utc"] = hour.start_utc
        out["rain_rate_5m_mm_h"] = hour.mm_h
        out["attribution"] = merge_credits(bundle.get("attribution"), credit_text(*RAIN_PIAF))
        return out

    async def _france_bundle(
        self,
        lat: float,
        lon: float,
        elevation_m: Optional[int] = None,
        include_hourly: bool = False,
        grid_deg: Optional[float] = None,
    ) -> Optional[dict[str, Any]]:
        """The weather of a point in France from the Météo-France models (``merge_france_bundle``); ``None`` when this is not
        configured, the point is outside the box, or the gateway cannot give it: Open-Meteo's public API then gives the weather.

        Open-Meteo's daily part (rain probability, the days after the fourth, the hourly cloud cover) and Météo-France's UV grid
        complete it; when either fails the bundle is still returned, without what it would have given. With ``include_hourly``,
        Open-Meteo's hourly part gives the freezing level of the hours (``with_freezing_level``), their UV index and their rain
        probability (``with_uv_and_rain_probability``): the models have none of the three; and, in France under 500 m, the
        temperatures from 48 hours ahead on (``with_later_temperatures``). Past its 6 hours, a part that cannot be
        read again gives nothing (``expired_fallback=False``), rather than an expired series served as fresh (ADR 0091); the answer
        held for a late instance of our own still stands in within its grace (ADR 0039). ``grid_deg`` affects the gateway read
        only (``0.01°`` for an explicit fine node, ADR 0098); Open-Meteo's parts stay on the 0.05° grid. ``forecast_grid_deg`` of
        the bundle is the step of the node the gateway was read at: ``grid_deg``, or the cell's when a new ``0.01°`` node was not
        let in (the hourly ceiling of ``MeteoFranceWeatherCollector``)."""
        if self.meteofrance_weather is None or not in_france_box(lat, lon):
            return None
        # Asked together: a cold point costs the slowest of them, not their sum. Open-Meteo's daily and hourly parts are the ones
        # the public fallback below would ask for anyway (same cache entries), so nothing is wasted when the gateway fails.
        france, public_daily, uv, public_hourly, rain_of_models, temperatures, winds = await asyncio.gather(
            self.meteofrance_weather.fetch_point(lat, lon, elevation_m=elevation_m, grid_deg=grid_deg),
            _or_none(self.open_meteo.fetch_daily(lat, lon, elevation_m=elevation_m)),
            self._uv_grids(),
            _or_none(self.open_meteo.fetch_hourly(lat, lon, elevation_m=elevation_m, expired_fallback=False)) if include_hourly else _none_coro(),
            self._rain_of_models(lat, lon),
            self._temperatures_of_models(lat, lon) if elevation_m is None else _none_coro(),
            self._winds_of_models(lat, lon) if elevation_m is None else _none_coro(),
            return_exceptions=True,
        )
        if isinstance(france, BaseException):
            return None
        if isinstance(public_daily, BaseException):
            public_daily = None
        if isinstance(uv, BaseException):
            uv = None
        bundle = merge_france_bundle(france, public_daily, uv, lat, lon, clock.wall())
        bundle["forecast_grid_deg"] = france.get("grid_deg")
        bundle["daily_age_s"] = public_daily.get("daily_age_s") if isinstance(public_daily, dict) else None
        hourly_part = public_hourly if isinstance(public_hourly, dict) else None
        bundle["place_elevation_m"] = first_known(france.get("elevation_m"), (hourly_part or {}).get("elevation_m"))
        if hourly_part is not None and elevation_m is None and "FR" in self.vigilances.countries.countries_for_point(lat, lon):
            # Measured in France only, and never at an altitude asked: a slope read at several heights keeps one model.
            bundle = with_later_temperatures(bundle, hourly_part, france.get("elevation_m"), clock.wall())
        bundle = with_france_day_winds(bundle, hourly_part)
        bundle = with_medium_hours(
            with_code_hours(
                with_temp_hours(
                    with_sky_hours(
                        with_rain_hours(with_uv_and_rain_probability(with_freezing_level(bundle, hourly_part), hourly_part), hourly_part),
                        hourly_part,
                    ),
                    hourly_part,
                ),
                hourly_part,
            ),
            hourly_part,
        )
        french_hours = [*(france.get("hourly_all") or []), *(france.get("later_hours") or [])]
        if bundle is not None and isinstance(winds, WindsOfModels):
            if self.tells_wind_direction:
                bundle = with_mean_direction(bundle, winds, french_hours, clock.wall())
            if self.tells_gusts:
                bundle = with_mean_gusts(bundle, winds, french_hours, clock.wall())
        if bundle is not None and isinstance(temperatures, TemperaturesOfModels):
            bundle = with_mean_temperature(bundle, temperatures, french_hours, france.get("elevation_m"), clock.wall())
        if bundle is None or not isinstance(rain_of_models, tuple):
            return bundle
        week = self.rain_mean is not None and self.rain_mean.week
        return with_mean_rain(bundle, *rain_of_models, france.get("later_hours") or [], clock.wall(), week)

    async def _with_icon_certainty(self, days: list[Any], lat: float, lon: float, offset_s: Optional[int]) -> tuple[list[Any], Optional[str]]:
        """``days`` with how far the scenarios agree with their icon, and the credit when one says it (ADR 0151); as they are out of France."""
        if self.scenario_shares is None or "FR" not in self.vigilances.countries.countries_for_point(lat, lon):
            return days, None
        told = with_icon_certainty(days, await self.scenario_shares.current(), lat, lon, offset_s, clock.wall())
        marked = any(getattr(day, "icon_certainty", None) is not None for day in told)
        return told, credit_text("icon_certainty") if marked else None

    async def _rain_of_models(self, lat: float, lon: float) -> Optional[tuple[Optional[RainOfModels], Optional[RainChance]]]:
        """What the models of the mean, and ECMWF's members, say of the rain of a place of France (ADR 0125); ``None`` elsewhere and when
        it is switched off. The share of the members is the one the daily part reads: no request more."""
        if self.rain_mean is None or "FR" not in self.vigilances.countries.countries_for_point(lat, lon):
            return None
        cell = snap_to_grid(lat, lon, self.open_meteo.grid_deg)
        forecast, chance = await asyncio.gather(self.rain_mean.at(*cell), self.open_meteo.rain_chance.at(*cell))
        return forecast, chance

    async def _temperatures_of_models(self, lat: float, lon: float) -> Optional[TemperaturesOfModels]:
        """What the models of the mean say of the temperature of a place of France (ADR 0129); ``None`` elsewhere, when it is switched off and out
        of its season (nothing is asked then)."""
        if self.temperature_mean is None or not temperature_mean_days(clock.wall(), 7200):  # summer time at both ends of the season
            return None
        if "FR" not in self.vigilances.countries.countries_for_point(lat, lon):
            return None
        forecast = await self.temperature_mean.at(*snap_to_grid(lat, lon, self.open_meteo.grid_deg))
        if forecast is None:
            for name in temperature_names_told(self.temperature_mean.later, self.temperature_mean.week, clock.wall(), 7200):
                means_told.note(name, SERVED)
        return forecast

    async def _winds_of_models(self, lat: float, lon: float) -> Optional[WindsOfModels]:
        """What the two other models of the mean say of the wind of a place of France (ADR 0133 and 0145); ``None`` elsewhere and when it is switched off."""
        if self.winds_of_models is None or "FR" not in self.vigilances.countries.countries_for_point(lat, lon):
            return None
        forecast = await self.winds_of_models.at(*snap_to_grid(lat, lon, self.open_meteo.grid_deg))
        if forecast is None:
            for name, told in (("wind_direction", self.tells_wind_direction), ("gusts", self.tells_gusts)):
                if told:
                    means_told.note(name, SERVED)
        return forecast

    async def _overseas_bundle(self, lat: float, lon: float, include_hourly: bool = False) -> Optional[dict[str, Any]]:
        """The weather of a point of the overseas territories from AROME-OM (``merge_overseas_bundle``); ``None`` when this is not configured,
        the point is outside the boxes or the windows of the gateway, or the gateway cannot give it: Open-Meteo's public API then gives the weather.

        Open-Meteo's daily part (rain probability, UV, the days the model does not cover) completes it; when it fails the bundle is still returned.
        The wind direction and the strongest gust of a day (``with_day_winds`` of ``meteofrance_weather``) come from the model's hours, else
        from Open-Meteo's hourly part when it is asked (``include_hourly``); a day neither covers keeps them unknown.
        With ``include_hourly``, Open-Meteo's hourly part (the one a full point asks for in France, kept 6 hours per cell) gives the UV index and
        the rain probability of the hours (``with_uv_and_rain_probability``), the pressure of the 24 hours before the current one, which
        the model has not (``with_past_pressure``), and the 3-hourly hours up to the 7th day (``with_medium_hours``); when it fails the
        bundle is still returned, without them, and so it is past its 6 hours when it cannot be read again (``expired_fallback=False``:
        never an expired series served as fresh, ADR 0091; the answer held for a late instance of our own still stands in within its
        grace, ADR 0039). ``medium_hourly`` goes to the web profile only, as everywhere; with an altitude this bundle is not used."""
        if self.meteofrance_overseas is None or not in_overseas_box(lat, lon):
            return None
        overseas, public_daily, public_hourly = await asyncio.gather(
            self.meteofrance_overseas.fetch_point(lat, lon),
            _or_none(self.open_meteo.fetch_daily(lat, lon)),
            _or_none(self.open_meteo.fetch_hourly(lat, lon, expired_fallback=False)) if include_hourly else _none_coro(),
            return_exceptions=True,
        )
        if isinstance(overseas, BaseException):
            return None
        if isinstance(public_daily, BaseException):
            public_daily = None
        bundle = merge_overseas_bundle(overseas, public_daily, clock.wall())
        if bundle is not None:
            bundle["daily_age_s"] = public_daily.get("daily_age_s") if isinstance(public_daily, dict) else None
        hourly_part = public_hourly if isinstance(public_hourly, dict) else None
        if bundle is not None:
            bundle["node_elevation_m"] = first_known(
                public_daily.get("node_elevation_m") if isinstance(public_daily, dict) else None, (hourly_part or {}).get("elevation_m")
            )
        now_hour = int(clock.wall()) // 3600 * 3600
        # The days after the model's horizon (about 38 hours) are Open-Meteo's daily ones, which carry no direction and no gust: they
        # take them from the model's hours where at least 18 of a day are there, else from Open-Meteo's hourly part, as in France.
        return with_france_day_winds(
            with_medium_hours(
                with_past_pressure(with_uv_and_rain_probability(bundle, hourly_part), hourly_part, now_hour), hourly_part
            ),
            hourly_part,
        )

    async def _uv_grids(self) -> Any:
        return await self.meteofrance_uv.uv_grids() if self.meteofrance_uv is not None else None

    async def _fetch_weather_sources(
        self,
        lat: float,
        lon: float,
        utc_offset_s: Optional[int] = None,
        include_hourly: bool = False,
        elevation_m: Optional[int] = None,
        forecast_grid_deg: Optional[float] = None,
    ) -> tuple[Optional[dict[str, Any]], bool]:
        """Fetch the weather of a GPS point: Open-Meteo, then MET Norway, then the stale cache.

        Returns ``(bundle, fallback_used)``. ``bundle`` is ``None`` when every source failed:
        the caller must then report the weather as unknown. The bundle carries the longest
        forecast (14 days): the caller keeps the days its profile needs. ``utc_offset_s`` (the
        zone configuration) only helps MET Norway to group its hourly series into local days.

        When ``include_hourly`` is True (non-compact ``/v1/point``) and Open-Meteo is used, its
        dedicated 6-hour ``hourly`` series (72h forecast + 24h past pressure) is fetched alongside
        ``fetch_point``; a failure of that optional part never drops the weather bundle. Past its 6 hours, a series that cannot be
        read again gives no hours (``expired_fallback=False``), rather than an expired series served as fresh: the bundle says
        nothing of its hours' age (ADR 0094, the rule of ADR 0091 for a point Open-Meteo serves whole); the answer held for a late
        instance of our own still stands in within its grace (ADR 0039).

        When the Open-Meteo call budget is used up, Open-Meteo hands back its expired entry: MET Norway
        is asked first, and that expired entry (marked stale) is served only when MET Norway has no
        fresh answer either. When the self-hosted Open-Meteo instance is late instead, the entry it hands back
        (``bundle["kept"]``, expired less than ``KEPT_ANSWER_GRACE_S`` ago) is served, marked stale, without asking MET Norway.

        ``elevation_m``: the altitude the weather is computed for (every provider is asked for it); ``None``, the altitude of the
        forecast cell. AROME-OM is then left aside: its gateway route takes no altitude, Open-Meteo gives the weather instead.
        """
        france = await self._france_bundle(
            lat, lon, elevation_m=elevation_m, include_hourly=include_hourly, grid_deg=forecast_grid_deg
        )
        if france is None and elevation_m is None and self.meteofrance_overseas is not None:
            overseas = await self._overseas_bundle(lat, lon, include_hourly=include_hourly)
            france = _read_at(overseas, self.meteofrance_overseas.grid_deg) if overseas is not None else None
        if france is not None:
            self.last_weather_fallback_used = False
            return france, False

        point_res: Any
        hourly_res: Any = None
        if include_hourly:
            point_res, hourly_res = await asyncio.gather(
                self.open_meteo.fetch_point(lat, lon, allow_stale_on_error=False, elevation_m=elevation_m),
                _or_none(self.open_meteo.fetch_hourly(lat, lon, elevation_m=elevation_m, expired_fallback=False)),
                return_exceptions=True,
            )
        else:
            try:
                point_res = await self.open_meteo.fetch_point(lat, lon, allow_stale_on_error=False, elevation_m=elevation_m)
            except Exception as exc:
                point_res = exc

        if not isinstance(point_res, BaseException):
            bundle = point_res
            if isinstance(hourly_res, dict) and (hourly_res.get("hourly_all") or hourly_res.get("medium_hours")):
                bundle = {
                    **bundle,
                    "place_elevation_m": hourly_res.get("elevation_m"),
                    "hourly_all": hourly_res.get("hourly_all") or [],
                    "rain_hours": hourly_res.get("rain_hours") or [],
                    "sky_hours": hourly_res.get("sky_hours") or [],
                    "temp_hours": hourly_res.get("temp_hours") or [],
                    "day_temps": hourly_res.get("day_temps") or [],
                    "code_hours": hourly_res.get("code_hours") or [],
                    "medium_hours": hourly_res.get("medium_hours") or [],
                    "daily_10d": with_day_winds(bundle.get("daily_10d") or [], hourly_res.get("wind_days") or []),
                    "attribution": merge_credits(
                        bundle.get("attribution"), credit_of_corrected_hours(hourly_res.get("hourly_all") or [])
                    ),
                }
            bundle = _read_at(bundle, self.open_meteo.grid_deg)
            if not bundle.get("stale"):
                self.last_weather_fallback_used = False
                return bundle, False
            if bundle.get("kept"):
                # Answers held while our own Open-Meteo instance was late, minutes past their lifetime (ADR 0039, amended on
                # 2026-11-30): served as they are, stale; MET Norway's shorter product does not replace them.
                self.last_weather_fallback_used = True
                return bundle, True
            try:
                relay = await self.met_norway.fetch_point(
                    lat, lon, allow_stale_on_error=True, utc_offset_s=utc_offset_s, elevation_m=elevation_m
                )
            except Exception:
                relay = None
            self.last_weather_fallback_used = True
            # A stale answer of MET Norway replaces Open-Meteo's only when it is the more recent of the two.
            if relay is not None and (not relay.get("stale") or _more_recent(relay, bundle)):
                return _read_at(relay, self.met_norway.grid_deg), True
            return bundle, True

        self.last_weather_fallback_used = True
        try:
            relay = await self.met_norway.fetch_point(
                lat, lon, allow_stale_on_error=True, utc_offset_s=utc_offset_s, elevation_m=elevation_m
            )
        except Exception:
            relay = None
        if relay is not None and not relay.get("stale"):
            return _read_at(relay, self.met_norway.grid_deg), True

        # Neither answers: the last answer held of the two, the more recent one (Open-Meteo's, the fuller, when they are as old).
        stale = self.open_meteo.get_stale_point(lat, lon, elevation_m)
        if stale is not None and (relay is None or not _more_recent(relay, stale)):
            return _read_at(as_stale_bundle(stale), self.open_meteo.grid_deg), True
        if relay is not None:
            return _read_at(relay, self.met_norway.grid_deg), True
        return None, False

    async def collect_hazards_with_status(self) -> tuple[list[HazardAlert], int, int]:
        """``collect_hazards_reading`` as ``(hazards, sources_ok, sources_total)``."""
        reading = await self.collect_hazards_reading()
        return reading.hazards, reading.sources_ok, reading.sources_total

    async def collect_hazards_reading(self) -> HazardReading:
        """Collect, de-duplicate and record the hazards.

        A source that raised (and has no cached value) counts as not answering, so an empty list from a working source can be
        told apart from "no source answered". A source that failed and serves its last answer (stale) is not counted either: its
        hazards are kept, and it is listed in ``stale`` with the age of that answer, up to ``HAZARD_STALE_MAX_AGE_S``; past it the
        source gives nothing.
        """
        collectors = self.hazard_collectors()
        results = await asyncio.gather(*(c.fetch() for c in collectors), return_exceptions=True)

        values: list[Any] = []
        stale: list[StaleSource] = []
        sources_ok = 0
        read_at = clock.wall()
        for collector, res in zip(collectors, results, strict=True):
            if isinstance(res, list) and getattr(collector, "hazards_have_an_end", False):
                res = self._in_force(collector.provider_id, res, read_at)  # an alert whose notice ended is left out, fresh or stale
            if not isinstance(res, list):
                values.append(res)
            elif not _served_stale(collector):
                sources_ok += 1
                values.append(res)
            elif (age := self._stale_age_within(collector, HAZARD_STALE_MAX_AGE_S.get(collector.provider_id, HAZARD_STALE_MAX_AGE_DEFAULT_S))) is not None:
                stale.append(StaleSource(provider=collector.provider_id, fetched_age_s=age))
                values.append(self._stale_reports(collector, res))
            else:
                values.append(None)  # too old to be served: the source gives nothing, as when it never answered
        raw_hazards: list[HazardAlert] = [h for value in values if isinstance(value, list) for h in value]
        stale_by_id = _stale_records(collectors, values, stale)
        await self._note_source_reads_async(collectors, values)

        if self.simulation_active and self.simulated_hazards:
            raw_hazards.extend(self.simulated_hazards)

        try:
            recent_fires = self.fires.recent_cached_set()
        except Exception:
            log.warning("the recent fires could not be read", exc_info=True)
            recent_fires = None
        # Fusing, annotating and recording every hazard of the world costs most of a ``GET /v1/point`` (about 80 %, profiled on
        # 2026-11-17), yet its inputs change only when a source is read again: the collectors hand back the very same cached lists
        # until then. While every input is the same object as last time, the last result is served again.
        inputs = _hazard_inputs(
            [value if isinstance(value, list) else None for value in values],
            self.simulated_hazards if self.simulation_active else None,
            self.monitored_zones,
            recent_fires,
            self.places.settings,
            self.storage,
        )
        memo = self._hazard_memo
        now = clock.wall()
        if memo is not None and memo.matches(inputs):
            if now - memo.recorded_at >= HAZARD_RECORD_REFRESH_S:
                # The history keeps "last seen active" (``updated_utc``) for the lasting hazards: refresh it now and then. A hazard
                # served stale was not seen again: its time stays that of the last answer that listed it.
                memo.recorded_at = now
                await clock.run_blocking(self._record_hazards, _seen_now(memo.hazards, stale_by_id))
            return HazardReading(list(memo.hazards), sources_ok, len(results), tuple(stale), _stale_of(memo.hazards, stale_by_id))

        def _fuse_annotate_and_record() -> list[HazardAlert]:
            fused = deduplicate_hazards(raw_hazards)
            enriched_items = [self._attach_nearest_monitored_zone(h) for h in fused]
            try:  # the places near each hazard; they never change a severity, and a failure of theirs never stops the hazards
                enriched_items = self.places.annotate(enriched_items, fires=recent_fires)
            except Exception:
                log.warning("near_places could not be worked out", exc_info=True)
            self._record_hazards(_seen_now(enriched_items, stale_by_id))
            return enriched_items

        enriched = await clock.run_blocking(_fuse_annotate_and_record)
        self._hazard_memo = _HazardMemo(inputs=inputs, hazards=tuple(enriched), recorded_at=now)
        return HazardReading(enriched, sources_ok, len(results), tuple(stale), _stale_of(enriched, stale_by_id))

    def _in_force(self, provider_id: str, hazards: list[HazardAlert], now: float) -> list[HazardAlert]:
        """``hazards`` without the alerts whose notice ended before ``now`` (``HazardAlert.ends_utc``).

        The very same list when none ended (a fresh answer reads as it always did), and the same filtered list as last time while
        the same alerts of the same answer are over: the fused hazards are made again only when one of their inputs is a new object
        (``_HazardMemo``)."""
        ended = tuple(i for i, h in enumerate(hazards) if h.ends_utc is not None and h.ends_utc < now)
        if not ended:
            return hazards
        held = self._in_force_memo.get(provider_id)
        if held is not None and held[0] is hazards and held[1] == ended:
            return held[2]
        gone = set(ended)
        kept = [h for i, h in enumerate(hazards) if i not in gone]
        self._in_force_memo[provider_id] = (hazards, ended, kept)
        return kept

    def _stale_reports(self, collector: Any, hazards: list[HazardAlert]) -> list[HazardAlert]:
        """Copies of the hazards of a source served stale, each marked so: the de-duplication never lets one win over a fresh report
        of the same event (a storm of the NHC read back after a restart against GDACS read now). The same list served again gives
        the same copies, so the fused hazards of the last reading are served again while nothing changed."""
        held = self._stale_reports_of.get(collector.provider_id)
        if held is not None and held[0] is hazards:
            return held[1]
        copies = [hazard.model_copy().marked_stale() for hazard in hazards]
        self._stale_reports_of[collector.provider_id] = (hazards, copies)
        return copies

    @staticmethod
    def _stale_age_within(collector: Any, max_age_s: int) -> Optional[int]:
        """The age of the answer ``collector`` holds, when it is at most ``max_age_s``; ``None`` past it or when none is held."""
        age = collector.cached_age_s()
        return age if age is not None and age <= max_age_s else None

    def _kp_age_within(self, status: SpaceWeatherStatus) -> Optional[int]:
        """The age of a stale Kp, when it is at most ``SPACE_WEATHER_STALE_MAX_AGE_S``; ``None`` past it.

        Counted from the start of its interval (``time_tag``), never less than the age of the read: a Kp read near the end of its
        interval is not three hours younger than it is. With no readable time, the age of the read."""
        read_age = self.swpc.cached_age_s()
        if read_age is None:
            return None
        age = read_age if status.measured_utc is None else max(read_age, int(clock.wall() - status.measured_utc))
        return age if age <= SPACE_WEATHER_STALE_MAX_AGE_S else None

    def _record_hazards(self, hazards: Any) -> None:
        """Write the hazards to the history; a failure of the storage never stops the hazards."""
        try:
            self.storage.record_hazards(hazards)
        except Exception:
            pass

    async def collect_and_fuse_hazards(self) -> list[HazardAlert]:
        """Collect USGS, EMSC, GDACS, NOAA NWS, USGS Volcano, the NHC and JTWC storms and the tsunami centres in parallel, de-duplicate and record them."""
        hazards, _, _ = await self.collect_hazards_with_status()
        return hazards

    def _attach_nearest_monitored_zone(self, hazard: HazardAlert) -> HazardAlert:
        """Attach the nearest watched zone, its distance, bearing and tsunami ETA to an alert."""
        zones = list(self.monitored_zones)
        if not zones:
            return hazard

        best_zone: Optional[dict[str, Any]] = None
        best_dist: float = float("inf")
        for z in zones:
            d = haversine_km(float(z["lat"]), float(z["lon"]), hazard.lat, hazard.lon)
            if d < best_dist:
                best_dist = d
                best_zone = z

        if best_zone is None:
            return hazard

        return enrich_hazard_for_point(
            hazard,
            ref_lat=float(best_zone["lat"]),
            ref_lon=float(best_zone["lon"]),
            zone_id=str(best_zone["id"]),
            zone_name=str(best_zone["name"]),
        )

    async def clouds_for_aurora(
        self, lat: float, lon: float
    ) -> tuple[Optional[list[tuple[int, Optional[float]]]], Optional[int], Optional[str]]:
        """The hourly cloud cover of the next 48 hours at a place, the local UTC offset and the credit of the source.

        Open-Meteo's daily request (shared with ``/v1/point``), then MET Norway; ``(None, None, None)`` when neither answers.
        """
        try:
            clouds, offset = await self.open_meteo.fetch_hourly_clouds(lat, lon)
            return clouds, offset, credit_text(*OPEN_METEO_WEATHER)
        except Exception:
            pass
        try:
            bundle = await self.met_norway.fetch_point(lat, lon, allow_stale_on_error=True)
        except Exception:
            return None, None, None
        if (bundle.get("current_age_s") or 0) > CLOUDS_STALE_MAX_AGE_S:
            return None, None, None
        return list(bundle.get("hourly_cloud_cover", [])), None, credit_text(*MET_NORWAY_WEATHER)

    async def get_space_weather_safe(self) -> SpaceWeatherStatus:
        """Read the NOAA SWPC space weather. If SWPC cannot be read every value is unknown (``None``).

        When SWPC fails after a good read its last answer is served, marked ``stale`` with its age, up to
        ``SPACE_WEATHER_STALE_MAX_AGE_S`` (one Kp interval); past it every value is unknown."""
        status = await _or_none(self.swpc.fetch())
        if status is None:
            status = SpaceWeatherStatus()
        elif _served_stale(self.swpc):
            age = self._kp_age_within(status)
            status = SpaceWeatherStatus() if age is None else status.model_copy(update={"stale": True, "fetched_age_s": age})
        if self.simulation_active and self.active_scenario == SimulationScenario.MEGA_TSUNAMI_JAPAN:
            return SpaceWeatherStatus(
                solar_kp=max(status.solar_kp or 0.0, 6.3),
                solar_storm_level="G2",
                gps_degraded=True,
                hf_radio_blackout_risk=True,
                attribution=SIMULATION_CREDIT,
            )
        return status

    async def get_flood_risk_safe(self, lat: float, lon: float) -> Optional[FloodRiskStatus]:
        """Read the GloFAS river discharge at ``lat, lon``; ``None`` when it cannot be read or not within ``FLOOD_POINT_WAIT_S``.

        The river discharge is one block of ``/v1/point`` among many and never enters ``local_alert_level``: the answer does not
        wait for it longer than that. A read that is late is not cancelled: the upstream request runs in its own task
        (``BaseCollector._coalesced_upstream``), shared and shielded from the caller, and fills the cache when it ends, so the
        next answer for the same cell has the value. What the caller drops here is its wait, not the request.
        """
        return _servable(await _or_none(asyncio.wait_for(self.flood.fetch_flood_risk(lat, lon), timeout=FLOOD_POINT_WAIT_S)))

    def is_in_vigieau_coverage(self, lat: float, lon: float) -> bool:
        """Return ``True`` offline when ``(lat, lon)`` lies inside a territory covered by VigiEau."""
        return any(code in VIGIEAU_COUNTRIES for code in self.vigilances.countries.countries_for_point(lat, lon))

    async def get_drought_safe(self, lat: float, lon: float, cell: Optional[float] = None) -> Optional[DroughtStatus]:
        """The compact drought block of ``/v1/point``: VigiEau's at the position inside its territories; with ``cell``, for a node outside
        them whose cell reaches into one, or for the node of a cell of the coast in no zone, VigiEau's in that part of the cell
        (``cell_part``, ADR 0092); else none. An outage or a spent budget is said (``unavailable``), never left out as outside France."""
        if self._read_in_its_cell(lat, lon, cell):
            if cell is None:
                return None
            try:
                found = await self._drought_of_cell_part(lat, lon, cell)
            except Exception as exc:
                self._log_unread_drought(exc)
                parts = self.drought_cell_nodes(lat, lon, cell)  # only here: every node abroad would pay for it twice
                return unread_point_status().model_copy(update={"cell_part": parts[0]}) if parts else None
            if found is None:
                return None
            part, fetched = found
            return point_status_of(fetched).model_copy(update={"cell_part": part})
        try:
            coast_part, fetched = await self._drought_at_node(lat, lon, cell)
        except Exception as exc:
            self._log_unread_drought(exc)
            return unread_point_status()
        status = point_status_of(fetched)
        return status if coast_part is None else status.model_copy(update={"cell_part": coast_part})

    @staticmethod
    def _log_unread_drought(exc: Exception) -> None:
        """An outage is counted by its collector; anything else is a fault of ours, said in the log by its kind only (no position)."""
        if not isinstance(exc, CollectorUnavailableError):
            log.warning("The drought of a point could not be read: %s", type(exc).__name__)

    def _on_land(self, lat: float, lon: float) -> bool:
        """Whether the bundled borders hold the position itself, without the margins of ``countries_for_point``. Offline."""
        countries = self.vigilances.countries
        return any(countries.distance_to_country_deg(code, lat, lon) == 0.0 for code in countries.countries_for_point(lat, lon))

    def _in_the_water(self, lat: float, lon: float) -> bool:
        """Whether the position is in no country's borders, nor in the gap the simplified borders leave between two countries. Offline."""
        return not self._on_land(lat, lon) and len(self.vigilances.countries.countries_for_point(lat, lon)) < 2

    def _on_uncovered_ground(self, lat: float, lon: float) -> bool:
        """Whether the bundled borders hold the position in a country VigiEau does not cover, and in none it covers. Offline."""
        countries = self.vigilances.countries
        holding = [c for c in countries.countries_for_point(lat, lon) if countries.distance_to_country_deg(c, lat, lon) == 0.0]
        return bool(holding) and not any(code in VIGIEAU_COUNTRIES for code in holding)

    def _at_the_quays_of_a_neighbour(self, lat: float, lon: float) -> bool:
        """Whether the position is on the ground of a country VigiEau does not cover, or so close that only the drawing of its coast leaves it out:
        the nearest country then, within ``QUAY_MARGIN_DEG``. Offline."""
        countries = self.vigilances.countries
        nearest = next(iter(countries.countries_for_point(lat, lon)), None)
        if nearest is None or nearest in VIGIEAU_COUNTRIES:
            return False
        distance = countries.distance_to_country_deg(nearest, lat, lon)
        return distance is not None and distance <= QUAY_MARGIN_DEG

    def _asked_abroad(self, lat: float, lon: float) -> bool:
        """Whether VigiEau is asked for this position at a node of its grid that is abroad: on the ground of a neighbour by the bundled
        borders, and in no department by the IGN's, which are finer (Menton and Ferney-Voltaire have their node on the ground of the
        neighbour by the first, and in France). Not said of French Guiana, whose outline by the IGN is not here. Offline."""
        if not self._on_uncovered_ground(lat, lon) or "FR" not in self.vigilances.countries.countries_for_point(lat, lon):
            return False
        holding = default_geometries().codes_holding(*snap_to_grid(lat, lon, self.vigieau.grid_step_deg))
        return not any(scheme == "NUTS3" and code in NUTS3_TO_DEPARTMENT for scheme, code in holding)

    def _cell_reaches_the_sea(self, lat: float, lon: float, cell: float) -> bool:
        """Whether a node of VigiEau's grid in the cell of width ``cell`` around ``(lat, lon)``, or the position itself, is in the water.
        Offline."""
        step, half = self.vigieau.grid_step_deg, cell / 2.0
        return self._in_the_water(lat, lon) or any(
            self._in_the_water(node_lat, node_lon)
            for node_lat in _grid_values(lat - half, lat + half, step)
            for node_lon in _grid_values(lon - half, lon + half, step)
        )

    def _read_in_its_cell(self, lat: float, lon: float, cell: Optional[float]) -> bool:
        """Whether the drought of the node of a cell is VigiEau's in the covered part of that cell: the node is outside VigiEau's territories,
        or abroad within the margin of the borders, where VigiEau has no zone and "no restriction" would be said of
        a place of France. A cell finer than VigiEau's grid holds no other node: its own answer stands. Offline."""
        if not self.is_in_vigieau_coverage(lat, lon):
            return True
        return cell is not None and cell >= self.vigieau.grid_step_deg and self._asked_abroad(lat, lon)

    async def _drought_at_node(
        self, lat: float, lon: float, cell: Optional[float]
    ) -> tuple[Optional[DroughtCellPart], Fetched[VigiEauZonesResult]]:
        """VigiEau's answer at a position inside its territories; for the node of a cell of the coast that VigiEau places in no zone, its
        answer in the part of the cell it does place in one, when there is one.

        The node of the cell of a seaside town is often in the water, where VigiEau has no zone: asked again with a commune, it says "no
        restriction", as for a point of a department checked and free of any (Dinard, 2026-12-26: "no restriction" in a town in crisis).
        Inland the node is on the ground, and its answer without a zone is VigiEau's word: nothing more is asked.

        A cell read without a zone is not read again while the answer of its node is the one it was read with: the nodes without a zone
        say "unavailable", which the collector keeps five minutes only. It is remembered only when the node was asked in the same
        minute and says "no restriction": an older answer says nothing of the health of VigiEau now, and an empty answer of a bad
        moment would hide a zone for an hour. When the part of the cell cannot be read, the failure is raised, never "no
        restriction": the simplified borders put on the ground some nodes that are in the water (Cancale, Perros-Guirec).

        A cell finer than VigiEau's grid (0.01°, the Android app) holds no other node of that grid than the one already asked: it is read
        at the nodes one step around that one. The cells that share a node share what was found around it, so that neighbours do not
        each ask again. A cell on the ground of a country VigiEau does not cover (Monaco), or at its quays, borrows nothing."""
        asked_at = clock.monotonic()
        fetched = await self.vigieau.fetch_point(lat, lon)
        if cell is None or fetched.value.zones:
            return None, fetched
        node = snap_to_grid(lat, lon, self.vigieau.grid_step_deg)
        small = cell < self.vigieau.grid_step_deg
        if small and self._at_the_quays_of_a_neighbour(lat, lon):
            return None, fetched
        key = (*node, 2.0 * self.vigieau.grid_step_deg) if small else (lat, lon, cell)
        if not self._cell_reaches_the_sea(*key):
            return None, fetched
        if self._cells_in_no_zone.get(key) is fetched.value:  # an old answer too: it is told with its age (``point_status_of``)
            return None, fetched
        found = await self._drought_of_cell_part(*key, old_none_is_a_failure=True, asked=node if small else None)
        if found is not None:
            return found
        just_asked = not fetched.stale and self.vigieau.point_stored_since(lat, lon, asked_at - NODE_JUST_ASKED_S)
        if just_asked and fetched.value.status == "confirmed_none":
            if len(self._cells_in_no_zone) >= CELLS_IN_NO_ZONE_MAX:
                self._cells_in_no_zone.clear()
            self._cells_in_no_zone[key] = fetched.value
        return None, fetched

    def drought_cell_nodes(self, lat: float, lon: float, cell: float) -> list[DroughtCellPart]:
        """The nodes of VigiEau's grid inside the cell of width ``cell`` around ``(lat, lon)`` that are in its territories (by the rule of
        ``is_in_vigieau_coverage``): those on the ground of a territory, the nearest to ``(lat, lon)`` first, then those on the ground of a
        neighbour, the nearest to the territory first, then those in the water. Offline."""
        step = self.vigieau.grid_step_deg
        half = cell / 2.0
        scale = math.cos(math.radians(lat))
        countries = self.vigilances.countries
        found: list[tuple[tuple[bool, float, float], float, float, str]] = []
        for node_lat in _grid_values(lat - half, lat + half, step):
            for node_lon in _grid_values(lon - half, lon + half, step):
                covered = [c for c in countries.countries_for_point(node_lat, node_lon) if c in VIGIEAU_COUNTRIES]
                if covered:
                    distance = round(math.hypot(node_lat - lat, (node_lon - lon) * scale), 9)
                    # In the water a node is in no zone; on the ground of a neighbour neither, unless the borders are off.
                    water = not self._on_land(node_lat, node_lon)
                    off = 0.0 if water else countries.distance_to_country_deg(covered[0], node_lat, node_lon) or 0.0
                    found.append(((water, off, distance), node_lat, node_lon, covered[0]))
        found.sort()
        return [DroughtCellPart(lat=node_lat, lon=node_lon, country=country) for _, node_lat, node_lon, country in found]

    async def _drought_of_cell_part(
        self, lat: float, lon: float, cell: float, *, old_none_is_a_failure: bool = False, asked: Optional[tuple[float, float]] = None
    ) -> Optional[tuple[DroughtCellPart, Fetched[VigiEauZonesResult]]]:
        """VigiEau's answer in the covered part of the cell of a node outside its territories, or in the water: at the nearest nodes of its grid there
        (``CELL_PART_MAX_NODES`` at most, each asked alone), the first VigiEau places in a zone. An answer without a zone
        is never taken: VigiEau says the same of a point outside France, so it would turn "not known" into "no restriction". None when
        no node is in a zone; a request that fails raises, as for a position, and with ``old_none_is_a_failure`` so does one whose old
        answer without a zone is served in its place, once no other node is found in a zone (the ground of a cell of the coast: asked with ``spare``, so that it never uses up the
        budget the other places need). ``asked`` is a node whose answer is known already: it is left out."""
        parts = [part for part in self.drought_cell_nodes(lat, lon, cell) if (part.lat, part.lon) != asked]
        not_read = False
        for part in parts[:CELL_PART_MAX_NODES]:
            try:
                fetched = await self.vigieau.fetch_point(part.lat, part.lon, with_commune=False, spare=old_none_is_a_failure)
            except CollectorUnavailableError:
                if not old_none_is_a_failure:
                    raise
                not_read = True  # a zone may be held for the next node
                continue
            if fetched.value.zones:
                return part, fetched
            not_read = not_read or (fetched.stale and old_none_is_a_failure)
        if not_read:
            raise CollectorUnavailableError("VigiEau did not answer for a part of the cell")
        return None

    async def get_short_term_safe(self, lat: float, lon: float) -> Optional[ShortTerm]:
        """The AROME-PI forecast of the next hours at ``lat, lon`` in the France box; ``None`` outside it or when the gateway gives none."""
        if self.meteofrance_shortterm is None or not in_france_box(lat, lon):
            return None
        return await self.meteofrance_shortterm.short_term(lat, lon)

    async def get_storms_safe(self, lat: float, lon: float) -> Optional[Storms]:
        """The lightning AROME forecasts around ``lat, lon`` (ADR 0055); ``None`` outside its domain, before a run was read, or when off."""
        if self.meteofrance_lightning is None or not in_arome_domain(lat, lon):
            return None
        return await _or_none(self.meteofrance_lightning.storms(lat, lon))

    async def get_probabilities_safe(self, lat: float, lon: float) -> Optional[Probabilities]:
        """The Météo-France ensemble probabilities at ``lat, lon`` in the France box; ``None`` outside it or when the gateway gives none."""
        if self.meteofrance_ensemble is None or not in_france_box(lat, lon):
            return None
        return await self.meteofrance_ensemble.probabilities(lat, lon)

    def is_in_avalanche_coverage(self, lat: float, lon: float) -> bool:
        """Return ``True`` offline when ``(lat, lon)`` lies inside SLF (CH/LI), Euregio (AT-07/IT-32-BZ/IT-32-TN), Météo-France BRA or NVE coverage."""
        source, _ = resolve_avalanche_coverage(
            lat,
            lon,
            euregio_index=self.euregio_avalanche.region_index,
            nve_index=self.nve_avalanche.region_index,
            countries=self.vigilances.countries,
        )
        return source is not None

    async def get_avalanche_safe(self, lat: float, lon: float) -> Optional[AvalancheStatus]:
        """Read the compact avalanche summary at ``lat, lon`` when in verified coverage; ``None`` otherwise."""
        source, regions = resolve_avalanche_coverage(
            lat,
            lon,
            euregio_index=self.euregio_avalanche.region_index,
            nve_index=self.nve_avalanche.region_index,
            countries=self.vigilances.countries,
        )
        if source is None:
            return None
        now_utc = datetime.fromtimestamp(clock.wall(), tz=timezone.utc)
        if source == "slf_avalanche":
            fetched = await _or_none(self.slf_avalanche.fetch_feed())
            if fetched is None:
                return None
            matched = fetched.value.match_point(lat, lon)
            active = [b for b in matched if is_bulletin_active(b, now_utc)]
            reg_id: Optional[str] = None
            reg_name: Optional[str] = None
            if "LI" in self.vigilances.countries.countries_for_point(lat, lon):
                li_region = next((r for b in active for r in b.regions if r.region_id == "CH-3311"), None)
                if li_region is not None:
                    reg_id = li_region.region_id
                    reg_name = li_region.name
            return summarize_point_avalanche(
                source="slf_avalanche",
                active_bulletins=active,
                stale=fetched.stale,
                fetched_age_s=fetched.age_s,
                region_id=reg_id,
                region_name=reg_name,
            )
        primary = regions[0] if regions else None
        if source == "meteofrance_bra":
            code = massif_code(primary) if primary is not None else None
            if self.meteofrance_bra is None or primary is None or code is None:
                return None
            bra = await _or_none(self.meteofrance_bra.fetch_massif(code))
            if bra is None:
                return None
            found = [bra.value.bulletin] if bra.value.bulletin is not None else []
            return summarize_point_avalanche(
                source="meteofrance_bra",
                active_bulletins=[b for b in found if is_bulletin_active(b, now_utc)],
                stale=bra.stale,
                fetched_age_s=bra.age_s,
                region_id=primary.region_id,
                region_name=primary.name,
            )
        if source == "nve_avalanche":
            if primary is None:
                return None
            nve = await _or_none(self.nve_avalanche.fetch_feed())
            if nve is None or (nve.value.regions_in_answer and primary.region_id not in nve.value.regions_in_answer):
                return None  # no answer, or an answer that does not know the region: nothing is claimed
            return summarize_point_avalanche(
                source="nve_avalanche",
                active_bulletins=[b for b in nve.value.match_region(primary.region_id) if is_bulletin_active(b, now_utc)],
                stale=nve.stale,
                fetched_age_s=nve.age_s,
                region_id=primary.region_id,
                region_name=primary.name,
            )
        fetched = await _or_none(self.euregio_avalanche.fetch_feed())
        if fetched is None:
            return None
        matched = fetched.value.match_regions([r.region_id for r in regions])
        active = [b for b in matched if is_bulletin_active(b, now_utc)]
        return summarize_point_avalanche(
            source="euregio_avalanche",
            active_bulletins=active,
            stale=fetched.stale,
            fetched_age_s=fetched.age_s,
            region_id=primary.region_id if primary else None,
            region_name=primary.name if primary else None,
        )

    async def get_avalanches(
        self,
        *,
        lat: float,
        lon: float,
        source: Optional[Literal["slf", "euregio", "meteofrance", "nve"]] = None,
        include_expired: bool = False,
        cell: Optional[float] = None,
    ) -> AvalancheResponse:
        """Return the detailed avalanche bulletins at ``lat, lon`` for verified open-data coverage.

        ``cell``: ``lat, lon`` is the node of a grid cell of this width that stands for a position the client keeps to itself; the answer
        then also carries the answer of every BRA massif and Euregio micro-region the cell touches (``cell_regions``, ADR 0092).
        """
        answer = await self._avalanches_at(lat=lat, lon=lon, source=source, include_expired=include_expired)
        if cell is None:
            return answer
        now_utc = datetime.fromtimestamp(clock.wall(), tz=timezone.utc)
        query = AvalancheQuery(lat=lat, lon=lon, cell=cell)
        regions = await self._avalanche_cell_regions(
            lat, lon, cell, query=query, source=source, include_expired=include_expired, now_utc=now_utc
        )
        return answer.model_copy(update={"query": query, "cell_regions": regions})

    async def _avalanche_cell_regions(
        self,
        lat: float,
        lon: float,
        cell: float,
        *,
        query: AvalancheQuery,
        source: Optional[str],
        include_expired: bool,
        now_utc: datetime,
    ) -> list[AvalancheCellRegion]:
        """The answer of each BRA massif and Euregio micro-region the cell of the node touches, read as for a point inside it: one cached
        request a massif (BRA), the one feed of the Euregio. A region whose bulletin cannot be read is ``unavailable``; the rest stands."""
        touching = regions_touching_cell(lat, lon, cell, euregio_index=self.euregio_avalanche.region_index, preferred_source=source)

        async def one(covered_by: AvalancheSourceId, region: AvalancheRegion) -> AvalancheCellRegion:
            try:
                if covered_by == "meteofrance_bra":
                    read = await self._get_bra_avalanches([region], query=query, now_utc=now_utc, include_expired=include_expired)
                else:
                    read = await self._get_euregio_avalanches([region], query=query, now_utc=now_utc, include_expired=include_expired)
            except CollectorUnavailableError:
                return AvalancheCellRegion(region_id=region.region_id, region_name=region.name, covered_by=covered_by, status="unavailable")
            return AvalancheCellRegion(
                region_id=region.region_id,
                region_name=read.region_name or region.name,
                covered_by=covered_by,
                status=read.status if read.status in ("active", "confirmed_none") else "unavailable",  # type: ignore[arg-type]
                max_danger_level=read.max_danger_level,
                max_danger_label=read.max_danger_label,
                bulletins=read.bulletins,
                stale=read.stale,
                fetched_age_s=read.fetched_age_s,
                attribution=read.attribution,
            )

        return list(await asyncio.gather(*(one(covered_by, region) for covered_by, region in touching)))

    async def _avalanches_at(
        self,
        *,
        lat: float,
        lon: float,
        source: Optional[Literal["slf", "euregio", "meteofrance", "nve"]] = None,
        include_expired: bool = False,
    ) -> AvalancheResponse:
        """The detailed avalanche bulletins at ``lat, lon`` (``get_avalanches`` without a cell)."""
        now_utc = datetime.fromtimestamp(clock.wall(), tz=timezone.utc)
        chosen, regions = resolve_avalanche_coverage(
            lat,
            lon,
            euregio_index=self.euregio_avalanche.region_index,
            nve_index=self.nve_avalanche.region_index,
            countries=self.vigilances.countries,
            preferred_source=source,
        )
        query = AvalancheQuery(lat=lat, lon=lon)
        if chosen is None:
            return AvalancheResponse(
                version=__version__,
                server_utc=now_utc,
                query=query,
                status="outside_coverage",
                covered_by=None,
                note=(
                    "Point lies outside verified avalanche bulletin coverage (SLF Switzerland/Liechtenstein, Avalanche.report Euregio "
                    "Tirol/Südtirol/Trentino, Météo-France BRA massifs and NVE forecast regions of Norway)."
                ),
                bulletins=[],
                stale=False,
                attribution=None,
            )

        if chosen == "slf_avalanche":
            try:
                fetched = await self.slf_avalanche.fetch_feed(allow_stale_on_error=True)
            except Exception as exc:
                raise CollectorUnavailableError(f"SLF avalanche feed is unavailable: {exc}") from exc
            matched = refresh_expiry_flags(fetched.value.match_point(lat, lon), now_utc)
            active = [b for b in matched if is_bulletin_active(b, now_utc)]
            returned = matched if include_expired else active
            reg_id: Optional[str] = None
            reg_name: Optional[str] = None
            if "LI" in self.vigilances.countries.countries_for_point(lat, lon):
                li_region = next((r for b in matched for r in b.regions if r.region_id == "CH-3311"), None)
                if li_region is not None:
                    reg_id = li_region.region_id
                    reg_name = li_region.name
            elif len(returned) == 1 and len(returned[0].regions) == 1:
                reg_id = returned[0].regions[0].region_id
                reg_name = returned[0].regions[0].name
            summary = summarize_point_avalanche(
                source="slf_avalanche",
                active_bulletins=active,
                stale=fetched.stale,
                fetched_age_s=fetched.age_s,
                region_id=reg_id,
                region_name=reg_name,
            )
            if active:
                note = f"{len(active)} active SLF CAAML v6 bulletin(s) matched at this coordinate."
            elif matched:
                latest_end = max((b.valid_until for b in matched if b.valid_until is not None), default=None)
                note = (
                    f"Point lies in SLF coverage; matched bulletin is not currently valid "
                    f"(latest valid_until: {latest_end.isoformat() if latest_end else 'unknown'})."
                )
            else:
                note = (
                    "Point lies in Switzerland/Liechtenstein (SLF coverage); no SLF avalanche bulletin "
                    "currently applies to this coordinate (outside active alpine snow regions or off-season)."
                )
            return AvalancheResponse(
                version=__version__,
                server_utc=now_utc,
                query=query,
                status="unavailable" if summary is None else summary.status,
                covered_by="slf_avalanche",
                note=note if summary is not None else NOT_READ_SINCE,
                region_id=reg_id,
                region_name=reg_name,
                max_danger_level=None if summary is None else summary.max_danger_level,
                max_danger_label=None if summary is None else summary.max_danger_label,
                bulletins=returned,
                stale=fetched.stale,
                fetched_age_s=fetched.age_s,
                attribution=SOURCE_LINKS["slf_avalanche"][1],
            )

        if chosen == "meteofrance_bra":
            return await self._get_bra_avalanches(regions, query=query, now_utc=now_utc, include_expired=include_expired)

        if chosen == "nve_avalanche":
            return await self._get_nve_avalanches(regions, query=query, now_utc=now_utc, include_expired=include_expired)

        return await self._get_euregio_avalanches(regions, query=query, now_utc=now_utc, include_expired=include_expired)

    async def _get_euregio_avalanches(
        self,
        regions: list[AvalancheRegion],
        *,
        query: AvalancheQuery,
        now_utc: datetime,
        include_expired: bool,
    ) -> AvalancheResponse:
        """The Euregio answer of the micro-region(s) holding the point, the smallest first (one feed for the whole Euregio)."""
        try:
            fetched = await self.euregio_avalanche.fetch_feed(allow_stale_on_error=True)
        except Exception as exc:
            raise CollectorUnavailableError(f"Euregio avalanche feed is unavailable: {exc}") from exc
        matched = refresh_expiry_flags(fetched.value.match_regions([r.region_id for r in regions]), now_utc)
        active = [b for b in matched if is_bulletin_active(b, now_utc)]
        returned = matched if include_expired else active
        primary = regions[0] if regions else None
        reg_id = primary.region_id if primary else None
        reg_name = primary.name if primary else None
        summary = summarize_point_avalanche(
            source="euregio_avalanche",
            active_bulletins=active,
            stale=fetched.stale,
            fetched_age_s=fetched.age_s,
            region_id=reg_id,
            region_name=reg_name,
        )
        if active:
            note = f"{len(active)} active Euregio CAAML v6 bulletin(s) matched for {reg_id or 'micro-region'}."
        elif matched:
            latest_end = max((b.valid_until for b in matched if b.valid_until is not None), default=None)
            note = (
                f"Point lies in Euregio micro-region {reg_id or ''}; latest published bulletin expired at "
                f"{latest_end.isoformat() if latest_end else 'unknown'} (off-season or expired)."
            )
        else:
            note = f"Point lies in Euregio micro-region {reg_id or ''}; no bulletin currently covers this micro-region."
        return AvalancheResponse(
            version=__version__,
            server_utc=now_utc,
            query=query,
            status="unavailable" if summary is None else summary.status,
            covered_by="euregio_avalanche",
            note=note if summary is not None else NOT_READ_SINCE,
            region_id=reg_id,
            region_name=reg_name,
            max_danger_level=None if summary is None else summary.max_danger_level,
            max_danger_label=None if summary is None else summary.max_danger_label,
            bulletins=returned,
            stale=fetched.stale,
            fetched_age_s=fetched.age_s,
            attribution=SOURCE_LINKS["euregio_avalanche"][1],
        )

    async def _get_nve_avalanches(
        self,
        regions: list[AvalancheRegion],
        *,
        query: AvalancheQuery,
        now_utc: datetime,
        include_expired: bool,
    ) -> AvalancheResponse:
        """The NVE warning of the forecast region holding the point (one request for every region of Norway, cached 30 minutes)."""
        primary = regions[0]
        region = primary.name or primary.region_id
        try:
            fetched = await self.nve_avalanche.fetch_feed(allow_stale_on_error=True)
        except Exception as exc:
            raise CollectorUnavailableError(f"NVE avalanche warnings are unavailable: {exc}") from exc
        feed = fetched.value
        if feed.regions_in_answer and primary.region_id not in feed.regions_in_answer:
            # NVE answered for its regions but not for this one: the outlines bundled here are older than NVE's regions.
            return AvalancheResponse(
                version=__version__,
                server_utc=now_utc,
                query=query,
                status="unavailable",
                covered_by="nve_avalanche",
                note=(
                    f"Point lies in NVE forecast region {region} of the outlines of this instance, but NVE's answer names no such region: "
                    "the outlines may be out of date."
                ),
                region_id=primary.region_id,
                region_name=primary.name,
                bulletins=[],
                stale=fetched.stale,
                fetched_age_s=fetched.age_s,
                attribution=None,
            )
        matched = refresh_expiry_flags(feed.match_region(primary.region_id), now_utc)
        active = [b for b in matched if is_bulletin_active(b, now_utc)]
        expired = [b for b in matched if b.is_expired]
        # The warning of the next day, once written, is not in force yet: it is not served.
        returned = active + expired if include_expired else active
        summary = summarize_point_avalanche(
            source="nve_avalanche",
            active_bulletins=active,
            stale=fetched.stale,
            fetched_age_s=fetched.age_s,
            region_id=primary.region_id,
            region_name=primary.name,
        )
        if active:
            note = f"{len(active)} active NVE avalanche warning(s) for forecast region {region}."
        elif expired:
            latest_end = max((b.valid_until for b in expired if b.valid_until is not None), default=None)
            note = (
                f"Point lies in NVE forecast region {region}; its latest warning expired at "
                f"{latest_end.isoformat() if latest_end else 'unknown'}."
            )
        else:
            kind = self.nve_avalanche.region_index.kind_of(primary.region_id)
            note = (
                f"Point lies in NVE forecast region {region}"
                + (f" (a type {kind} region)" if kind else "")
                + "; NVE publishes no assessed warning for it right now (its answer gives danger level 0, not assessed)."
            )
        return AvalancheResponse(
            version=__version__,
            server_utc=now_utc,
            query=query,
            status="unavailable" if summary is None else summary.status,
            covered_by="nve_avalanche",
            note=note if summary is not None else NOT_READ_SINCE,
            region_id=primary.region_id,
            region_name=primary.name,
            max_danger_level=None if summary is None else summary.max_danger_level,
            max_danger_label=None if summary is None else summary.max_danger_label,
            bulletins=returned,
            stale=fetched.stale,
            fetched_age_s=fetched.age_s,
            attribution=SOURCE_LINKS["nve_avalanche"][1],
        )

    async def _get_bra_avalanches(
        self,
        regions: list[AvalancheRegion],
        *,
        query: AvalancheQuery,
        now_utc: datetime,
        include_expired: bool,
    ) -> AvalancheResponse:
        """The Météo-France BRA answer of the massif holding the point (one request, cached 30 minutes)."""
        primary = regions[0]
        massif = primary.name or primary.region_id
        code = massif_code(primary)
        if self.meteofrance_bra is None or code is None:
            # The massif is known offline but its bulletin cannot be read: say so rather than claim "outside coverage".
            return AvalancheResponse(
                version=__version__,
                server_utc=now_utc,
                query=query,
                status="unavailable",
                covered_by="meteofrance_bra",
                note=(
                    f"Point lies in Météo-France BRA massif {massif}, but this instance has no Météo-France API key "
                    f"({KEY_ENV}), so the bulletin is not read."
                ),
                region_id=primary.region_id,
                region_name=primary.name,
                bulletins=[],
                stale=False,
                attribution=None,
            )
        try:
            fetched = await self.meteofrance_bra.fetch_massif(code, allow_stale_on_error=True)
        except Exception as exc:
            raise CollectorUnavailableError(f"Météo-France BRA is unavailable: {exc}") from exc
        found = [fetched.value.bulletin] if fetched.value.bulletin is not None else []
        matched = refresh_expiry_flags(found, now_utc)
        active = [b for b in matched if is_bulletin_active(b, now_utc)]
        returned = matched if include_expired else active
        summary = summarize_point_avalanche(
            source="meteofrance_bra",
            active_bulletins=active,
            stale=fetched.stale,
            fetched_age_s=fetched.age_s,
            region_id=primary.region_id,
            region_name=primary.name,
        )
        if active:
            note = f"{len(active)} active Météo-France BRA bulletin(s) matched for massif {massif}."
        elif matched:
            latest_end = max((b.valid_until for b in matched if b.valid_until is not None), default=None)
            note = (
                f"Point lies in Météo-France BRA massif {massif}; latest published bulletin expired at "
                f"{latest_end.isoformat() if latest_end else 'unknown'} (off-season or expired)."
            )
        else:
            note = f"Point lies in Météo-France BRA massif {massif}; Météo-France publishes no bulletin for this massif right now."
        return AvalancheResponse(
            version=__version__,
            server_utc=now_utc,
            query=query,
            status="unavailable" if summary is None else summary.status,
            covered_by="meteofrance_bra",
            note=note if summary is not None else NOT_READ_SINCE,
            region_id=primary.region_id,
            region_name=primary.name,
            max_danger_level=None if summary is None else summary.max_danger_level,
            max_danger_label=None if summary is None else summary.max_danger_label,
            bulletins=returned,
            stale=fetched.stale,
            fetched_age_s=fetched.age_s,
            attribution=SOURCE_LINKS["meteofrance_bra"][1],
        )

    async def get_drought_zones(
        self,
        *,
        lat: Optional[float] = None,
        lon: Optional[float] = None,
        commune: Optional[str] = None,
        water_type: Optional[DroughtWaterType] = None,
        profile: Optional[DroughtProfile] = None,
        cell: Optional[float] = None,
    ) -> DroughtResponse:
        """Return detailed VigiEau restriction zones and usage rules for a French position or commune INSEE code.

        ``cell``: the position is the node of a grid cell of this width; outside VigiEau's territories, or in no zone on the coast, the answer is read in the part of
        the cell inside them, when there is one VigiEau places in a zone (``cell_part``, ADR 0092)."""
        now_utc = int(time.time())
        attribution = credit_text(*DROUGHT)
        query: dict[str, Any] = {
            "lat": lat,
            "lon": lon,
            "snapped_lat": None,
            "snapped_lon": None,
            "commune": commune.strip().upper() if commune else None,
            "water_type": water_type,
            "profile": profile,
        }
        if cell is not None:
            query["cell"] = cell
        cell_part: Optional[DroughtCellPart] = None
        if commune is None:
            assert lat is not None and lon is not None
            if self._read_in_its_cell(lat, lon, cell):
                found = await self._drought_of_cell_part(lat, lon, cell) if cell is not None else None
                if found is None:
                    return DroughtResponse(
                        server_utc=now_utc,
                        query=query,
                        status="outside_coverage",
                        note=(
                            "This coordinate is outside VigiEau coverage (metropolitan France and overseas "
                            "departments 971-974, 976). No upstream request was sent."
                            if cell is None or not self.drought_cell_nodes(lat, lon, cell)
                            else "This coordinate is outside VigiEau coverage, and VigiEau placed none of the nodes of its grid asked in "
                            "the covered part of the cell in a zone: the drought there is not known."
                        ),
                        attribution=attribution,
                    )
                cell_part, fetched = found
            else:
                cell_part, fetched = await self._drought_at_node(lat, lon, cell)
        else:
            fetched = await self.vigieau.fetch_commune(commune)

        raw = result_now(fetched)
        query["snapped_lat"] = raw.snapped_lat
        query["snapped_lon"] = raw.snapped_lon
        if raw.status in ("ambiguous_commune", "invalid_query"):
            return DroughtResponse(
                server_utc=now_utc,
                query=query,
                status=raw.status,
                note=raw.note,
                ambiguous_water_types=list(raw.ambiguous_water_types),
                stale=fetched.stale,
                fetched_age_s=fetched.age_s if fetched.stale else None,
                attribution=attribution,
            )

        filtered = filter_vigieau_zones(raw.zones, water_type=water_type, profile=profile)
        max_level = worst_drought_level([z.level for z in filtered])
        departments = [z.department for z in filtered if z.department]
        asked = raw.availability.get(water_type) if water_type is not None and not filtered else None
        if raw.status == "unavailable" or (asked is not None and asked.status == "unavailable"):
            in_force: Optional[bool] = None
        elif raw.status == "confirmed_none":
            in_force = False
        else:
            in_force = restrictions_in_force_for(max_level)
        return DroughtResponse(
            server_utc=now_utc,
            query=query,
            status=raw.status,
            note=raw.note or VIGIEAU_LEGAL_NOTE,
            max_level=max_level,
            restrictions_in_force=in_force,
            department=departments[0] if departments else None,
            zones=filtered,
            availability=dict(raw.availability),
            as_of=latest_vigieau_as_of(raw.availability),
            cell_part=cell_part,
            stale=fetched.stale,
            fetched_age_s=fetched.age_s if fetched.stale else None,
            attribution=attribution,
        )

    async def get_drought_departments(
        self,
        *,
        department: Optional[str] = None,
        region: Optional[str] = None,
        bassin_versant: Optional[str] = None,
        min_level: Optional[DroughtLevel] = None,
        date: Optional[str] = None,
    ) -> DroughtDepartmentsResponse:
        """Return VigiEau departmental maximum drought levels across France, filtered locally when possible."""
        fetched = await self.vigieau.fetch_departments(date=date, bassin_versant=bassin_versant)
        items = departments_now(fetched)
        if department is not None:
            wanted_dep = department.strip().upper()
            items = [d for d in items if d.code.upper() == wanted_dep]
        if region is not None:
            needle = region.strip().casefold()
            items = [d for d in items if needle in (d.region or "").casefold()]
        if min_level is not None:
            min_rank = DROUGHT_LEVEL_RANK[min_level]
            items = [d for d in items if DROUGHT_LEVEL_RANK.get(d.max_level or "", 0) >= min_rank]
        return DroughtDepartmentsResponse(
            server_utc=int(time.time()),
            count=len(items),
            departments=items,
            stale=fetched.stale,
            fetched_age_s=fetched.age_s if fetched.stale else None,
            attribution=credit_text(*DROUGHT),
        )

    async def get_air_quality_safe(self, lat: float, lon: float) -> Optional[AirQualityStatus]:
        """Read air quality, UV and dust at ``lat, lon``; ``None`` when it cannot be read, or only in an answer too old to be served."""
        return _servable(await self._air_quality_of_any_age(lat, lon))

    async def _air_quality_of_any_age(self, lat: float, lon: float) -> Optional[AirQualityStatus]:
        """``get_air_quality_safe`` whatever the age of the answer held: its pollens have peaks for days to come."""
        status = await _or_none(self.air_quality.fetch_air_quality(lat, lon))
        if self.simulation_active and self.active_scenario == SimulationScenario.VOLCANO_ERUPTION_ICELAND:
            return AirQualityStatus(
                european_aqi=max(status.european_aqi or 0, 145) if status else 145,
                us_aqi=max(status.us_aqi or 0, 180) if status else 180,
                pm2_5_ugm3=max(status.pm2_5_ugm3 or 0.0, 65.0) if status else 65.0,
                pm10_ugm3=max(status.pm10_ugm3 or 0.0, 190.0) if status else 190.0,
                uv_index=status.uv_index if status else None,
                dust_ugm3=max(status.dust_ugm3 or 0.0, 240.0) if status else 240.0,
                ash_or_dust_warning=True,
                pollens=status.pollens if status else None,
                attribution=SIMULATION_CREDIT,
            )
        return status

    async def get_pollens(self, lat: float, lon: float) -> PollensResponse:
        """Return CAMS European pollen observations and 4-day daily peaks for ``lat, lon``."""
        grid_lat, grid_lon = snap_to_grid(lat, lon, self.air_quality.grid_deg)
        now_utc = int(time.time())
        if not is_in_cams_europe(grid_lat, grid_lon):
            return PollensResponse(
                server_utc=now_utc,
                lat=round(lat, 4),
                lon=round(lon, 4),
                grid_lat=grid_lat,
                grid_lon=grid_lon,
                coverage="outside_europe",
                status="outside_coverage",
                pollens=None,
                stale=False,
                attribution=None,
            )
        aqi_status = await self._air_quality_of_any_age(lat, lon)
        pollens = aqi_status.pollens if aqi_status is not None else None
        if pollens is None:
            return PollensResponse(
                server_utc=now_utc,
                lat=round(lat, 4),
                lon=round(lon, 4),
                grid_lat=grid_lat,
                grid_lon=grid_lon,
                coverage="cams_europe",
                status="unavailable",
                pollens=None,
                stale=bool(aqi_status.stale) if aqi_status is not None else False,
                attribution=None,
            )
        return PollensResponse(
            server_utc=now_utc,
            lat=round(lat, 4),
            lon=round(lon, 4),
            grid_lat=grid_lat,
            grid_lon=grid_lon,
            coverage="cams_europe",
            status="available",
            pollens=pollens,
            stale=pollens.stale,
            attribution=pollens.attribution,
        )

    @staticmethod
    def _with_air_quality(
        current: Optional[CurrentWeather], aqi_status: Optional[AirQualityStatus]
    ) -> Optional[CurrentWeather]:
        """Complete the current weather with the EAQI and, when the weather has none, the UV index."""
        if current is None or aqi_status is None or _past_now(aqi_status):
            return current
        uv = current.uv_index if current.uv_index is not None else aqi_status.uv_index
        return current.model_copy(update={"aqi_eu": aqi_status.european_aqi, "uv_index": uv})

    async def build_point_response(
        self,
        lat: float,
        lon: float,
        marine: bool = False,
        radius_km: float = 500.0,
        sog_knots: Optional[float] = None,
        cog_deg: Optional[float] = None,
        device_type: DeviceType = DeviceType.TAB5,
        max_hazards: Optional[int] = None,
        compact: bool = True,
        fire_radius_km: float = NEARBY_RADIUS_DEFAULT_KM,
        elevation_m: Optional[int] = None,
        cell: Optional[float] = None,
        forecast_grid: Optional[float] = None,
        _forecast_grid_checked: bool = False,
    ) -> PointResponse:
        """Build the ``/v1/point`` response for a GPS device (boat, M5Stack Tab5, vehicle). ``elevation_m``: the altitude of the
        weather (current, days, hours); the other blocks stay those of the place. ``cell``: the position is the node of a grid cell of
        this width, for the drought (``get_drought_safe``, ADR 0092). ``forecast_grid``: explicit forecast grid node step (``0.01`` in
        metropolitan France and Corsica for watched places, ``0.05`` elsewhere; ADR 0098)."""
        if _forecast_grid_checked:
            fine_grid_deg = FINE_FORECAST_GRID_DEG if forecast_grid == FINE_FORECAST_GRID_DEG else None
        else:
            fine_grid_deg = self.validate_forecast_grid(lat, lon, forecast_grid)
        include_marine = bool(marine or device_type == DeviceType.MARINE)
        # The radar of the area the point lies in: metropolitan France, an overseas mosaic (ADR 0037), else Europe's (OPERA) or
        # North America's (ECCC, ADR 0068); none elsewhere.
        if in_france_box(lat, lon):
            radar_area: Optional[str] = RADAR_FRANCE
        else:
            radar_area = overseas_area_of(lat, lon) or world_area_of(lat, lon)
        with_fog = (
            not compact
            and self.meteofrance_obs is not None
            and in_france_box(lat, lon)  # a rectangle: Brussels, Turin and Barcelona are in it
            and "FR" in self.vigilances.countries.countries_for_point(lat, lon)
        )
        days_count = 5 if compact else MAX_FORECAST_DAYS
        limit_hazards = max_hazards or DEVICE_DEFAULT_MAX_HAZARDS.get(device_type, 15)
        now_s = clock.wall()

        (
            (weather_bundle, fallback_used),
            hazard_reading,
            space_status,
            flood_status,
            aqi_status,
            radar_meta,
            marine_conditions,
            fires_nearby,
            drought_status,
            avalanche_status,
            france_radar_frames,
            short_term,
            probabilities,
            storms,
            rain_now,
            visibility_read,
        ) = await asyncio.gather(
            self.fetch_weather_with_fallback(
                lat,
                lon,
                include_hourly=not compact,
                elevation_m=elevation_m,
                forecast_grid_deg=fine_grid_deg,
            ),
            self.collect_hazards_reading(),
            self.get_space_weather_safe(),
            self.get_flood_risk_safe(lat, lon),
            self.get_air_quality_safe(lat, lon),
            _or_none(self.rainviewer.fetch()) if self.rainviewer_enabled else _none_coro(),
            _or_none(self.marine.fetch_marine(lat, lon)) if include_marine else _none_coro(),
            _or_none(self.fires.nearby(lat, lon, fire_radius_km)),
            self.get_drought_safe(lat, lon, cell),
            self.get_avalanche_safe(lat, lon),
            self.meteofrance_radar.frames(radar_area) if self.meteofrance_radar is not None and radar_area is not None else _none_coro(),
            self.get_short_term_safe(lat, lon),
            self.get_probabilities_safe(lat, lon),
            self.get_storms_safe(lat, lon),
            # Whether it rains now, measured by the radar of Météo-France where its rain of the next minutes is read (ADR 0082).
            measured_rain_now(self.meteofrance_radar, lat, lon, now_s),
            # The visibility the stations measure (ADR 0123): the package already read for the wind, whole answer only.
            read_visibility(self.meteofrance_obs) if with_fog and self.meteofrance_obs is not None else _none_coro(),
        )
        radar_meta = radar_meta or {}
        # In France and in the overseas areas of its radars the radar is Météo-France's, in Europe OPERA's and in North America ECCC's,
        # relayed by this API (``GET /v1/radar/{area}``); elsewhere, or when the gateway has no complete image for the point, RainViewer's when it is on.
        if france_radar_frames is not None and radar_area is not None:
            selected_epoch = (
                france_radar_frames.latest_complete_epoch
                if radar_area == "europe"
                else france_radar_frames.epochs[-1]
            )
            if selected_epoch is not None:
                radar_meta = {
                    "radar_tile_url_template": radar_tile_path(radar_area).replace(
                        "{epoch}", france_radar_frames.stamp_of(selected_epoch)
                    ),
                    "radar_timestamp_utc": selected_epoch,
                    "credit": credits_of(radar_area, complete=france_radar_frames.is_complete(selected_epoch)),
                }

        if include_marine and self.simulation_active and self.active_scenario == SimulationScenario.SEVERE_SQUALL_MARINE:
            marine_conditions = MarineConditions(
                wave_height_m=5.4,
                wave_direction_deg=285,
                wave_period_s=12.5,
                swell_wave_height_m=4.8,
                swell_wave_direction_deg=290,
                swell_wave_period_s=14.0,
                ocean_current_velocity_kmh=6.8,
                ocean_current_direction_deg=105,
                sea_state_label="VERY_ROUGH",
                navigation_warning=True,
                attribution=SIMULATION_CREDIT,
            )

        marine_conditions = _servable(marine_conditions)
        all_hazards = hazard_reading.hazards
        hazards_sources_ok, hazards_sources_total = hazard_reading.sources_ok, hazard_reading.sources_total
        if hazards_sources_total == 0 or hazards_sources_ok == 0:
            hazards_coverage: Literal["complete", "partial", "unavailable"] = "unavailable"
        elif hazards_sources_ok < hazards_sources_total:
            hazards_coverage = "partial"
        else:
            hazards_coverage = "complete"
        hazards_known = hazards_sources_ok > 0 or (self.simulation_active and bool(self.simulated_hazards))

        enriched_nearby: list[HazardAlert] = []
        local_level: Optional[SeverityLevel] = SeverityLevel.GREEN if hazards_known else None

        for h in all_hazards:
            enriched = enrich_hazard_for_point(
                h, ref_lat=lat, ref_lon=lon, zone_id="gps_point", zone_name="GPS position"
            )
            dist = enriched.distance_to_zone_km if enriched.distance_to_zone_km is not None else 99999.0
            if dist <= radius_km or enriched.severity == SeverityLevel.RED:
                enriched_nearby.append(enriched)
                if dist <= radius_km and (
                    local_level is None or SEVERITY_RANK[enriched.severity] > SEVERITY_RANK[local_level]
                ):
                    local_level = enriched.severity

        enriched_nearby.sort(
            key=lambda x: (
                0 if (x.distance_to_zone_km if x.distance_to_zone_km is not None else 99999.0) <= radius_km else 1,
                -SEVERITY_RANK[x.severity],
                x.distance_to_zone_km if x.distance_to_zone_km is not None else 99999.0,
            )
        )
        enriched_nearby = enriched_nearby[:limit_hazards]
        if compact:  # the 16 KiB profile carries no `near_places` (docs/decisions/0008-sensitive-points.md): ask `compact=false`
            enriched_nearby = [h.model_copy(update={"near_places": None}) for h in enriched_nearby]

        rain_nowcast = rain_nowcast_of(weather_bundle, radar_meta, rain_now, now_s)

        if marine_conditions and marine_conditions.navigation_warning and not _past_now(marine_conditions):
            if local_level is None or SEVERITY_RANK[SeverityLevel.ORANGE] > SEVERITY_RANK[local_level]:
                local_level = SeverityLevel.ORANGE

        # River discharge never raises the level: the source gives no flood threshold (see flood_air.parse_response).

        if aqi_status is not None and aqi_status.ash_or_dust_warning and not _past_now(aqi_status):
            if local_level is None or SEVERITY_RANK[SeverityLevel.ORANGE] > SEVERITY_RANK[local_level]:
                local_level = SeverityLevel.ORANGE

        current_weather = self._with_air_quality(weather_bundle["current"], aqi_status) if weather_bundle else None
        if current_weather is not None:
            current_weather = _with_measured_rain(
                current_weather, rain_now, forecast_step_now(rain_nowcast.start_utc, rain_nowcast.rate_5m_mm_h, now_s)
            )
        if weather_bundle:
            weather_bundle = _with_rain_in_progress(weather_bundle, current_weather, rain_nowcast, now_s)
            weather_bundle, current_weather = self._with_cloud_image(lat, lon, now_s, weather_bundle, current_weather, rain_nowcast, rain_now, 0 if compact else None)
        hourly_points = None
        medium_hourly = None
        pressure_history = None
        air_hourly = None
        rain_hourly = None
        sky_hourly = None
        temp_hourly = None
        against_yesterday = None
        code_hourly = None
        moon = None
        certainty_credit = None
        daily = list(weather_bundle.get("daily_10d") or [])[:days_count] if weather_bundle else []
        if not compact:
            now_wall = int(clock.wall())
            # The Moon is computed, not asked to a provider: in a thread (about 25 ms for a place not seen today), kept for the day.
            moon = await clock.run_blocking(moon_sky, lat, lon, now_wall)
            if weather_bundle and weather_bundle.get("hourly_all"):
                hourly_points, pressure_history = split_hourly_series(
                    list(weather_bundle["hourly_all"]), reference_utc=now_wall
                )
            if device_type == DeviceType.WEB and weather_bundle and weather_bundle.get("medium_hours"):
                last_hourly_utc = (
                    hourly_points[-1].time_utc
                    if hourly_points
                    else (now_wall + OpenMeteoCollector.HOURLY_DETAIL_HOURS * 3600)
                )
                medium_end_utc = now_wall + 168 * 3600
                medium_by_time = {
                    p.time_utc: p
                    for p in weather_bundle["medium_hours"]
                    if isinstance(p, HourlyWeatherPoint) and last_hourly_utc < p.time_utc <= medium_end_utc
                }
                medium_hourly = [medium_by_time[t] for t in sorted(medium_by_time)] or None
            rain_hourly = rain_hourly_of(weather_bundle, now_wall)
            sky_hourly = sky_hourly_of(weather_bundle, now_wall)
            temp_hourly = temp_hourly_of(weather_bundle, now_wall)
            against_yesterday = compared_with_yesterday(weather_bundle, now_wall)
            code_hourly = code_hourly_of(weather_bundle, now_wall)
            if weather_bundle:
                daily = with_night_rain(daily, weather_bundle.get("utc_offset_s"), now_wall, rain_hourly, code_hourly)
                daily = with_day_extremes(daily, lat, lon, weather_bundle.get("utc_offset_s"), temp_hourly)
                daily, certainty_credit = await self._with_icon_certainty(daily, lat, lon, weather_bundle.get("utc_offset_s"))
            if aqi_status is not None:
                air_hourly = aqi_status.hourly_series

        return PointResponse(
            version="1.1",
            server_utc=int(time.time()),
            device_type=device_type,
            compact=compact,
            coordinates=GPSCoordinates(
                lat=round(lat, 4),
                lon=round(lon, 4),
                sog_knots=sog_knots,
                cog_deg=cog_deg,
                elevation_m=elevation_m,
            ),
            utc_offset_s=weather_bundle.get("utc_offset_s") if weather_bundle else None,
            # The grid of the node the weather was read at, as the provider that answered says it (``_read_at``): the 0.01° node
            # only when the gateway gave it there (ADR 0098), else the cell of that provider's grid (``VIGIE_GRID_FORECAST_DEG``).
            forecast_grid_deg=(weather_bundle.get("forecast_grid_deg") or self.open_meteo.grid_deg) if weather_bundle else None,
            forecast_elevation_m=_forecast_elevation(elevation_m, weather_bundle),
            weather_provider=str(weather_bundle["provider_name"]) if weather_bundle else None,
            fallback_used=bool(weather_bundle) and fallback_used,
            weather_attribution=(
                merge_credits(weather_bundle.get("attribution"), certainty_credit, aqi_status.attribution if aqi_status else None)
                if weather_bundle
                else None
            ),
            local_alert_level=local_level,
            hazards_coverage=hazards_coverage,
            hazards_sources_ok=hazards_sources_ok,
            hazards_sources_total=hazards_sources_total,
            hazards_sources_stale=list(hazard_reading.stale) or None,
            current=current_weather,
            current_age_s=weather_bundle.get("current_age_s") if weather_bundle and current_weather is not None else None,
            daily_age_s=weather_bundle.get("daily_age_s") if weather_bundle and weather_bundle.get("daily_10d") else None,
            daily=daily,
            hourly=hourly_points,
            medium_hourly=medium_hourly,
            pressure_history=pressure_history,
            air_hourly=air_hourly,
            rain_nowcast=rain_nowcast,
            rain_hourly=rain_hourly,
            sky_hourly=sky_hourly,
            temp_hourly=temp_hourly,
            compared_with_yesterday=against_yesterday,
            code_hourly=code_hourly,
            moon=moon,
            marine=marine_conditions,
            flood_risk=flood_status,
            air_quality=aqi_status,
            space_weather=space_status,
            nearby_hazards=enriched_nearby,
            # Informative only: the fires never enter ``local_alert_level`` (a hotspot is a satellite pixel, not a warning).
            fires_nearby=fires_nearby,
            disclaimer=fires_disclaimer_for(enriched_nearby),
            # Informative only: VigiEau drought restrictions never enter ``local_alert_level``.
            drought=drought_status,
            # Informative only: CAAML avalanche danger ratings never enter ``local_alert_level``.
            avalanche=avalanche_status,
            # Informative only: the AROME-PI forecast of the next hours never enters ``local_alert_level`` (a model forecast, not a warning).
            # The compact profile (16 KiB) keeps the levels and leaves out the 24 steps (about 2.5 KB): ask ``compact=false`` for them.
            short_term=short_term.model_copy(update={"steps": []}) if short_term is not None and compact else short_term,
            # Informative only: the ensemble probabilities never enter ``local_alert_level`` (a model forecast, not a warning). The compact
            # profile keeps the windows of the next 24 hours of PE-AROME; ``compact=false`` gives all of them (up to 51 hours).
            probabilities=compact_probabilities(probabilities, clock.wall()) if probabilities is not None and compact else probabilities,
            # Informative only: the lightning AROME forecasts never enters ``local_alert_level`` (a model forecast, not a warning). The compact
            # profile keeps the span of the next 24 hours and leaves out the hours: ask ``compact=false`` for them.
            storms=compact_storms(storms) if storms is not None and compact else storms,
            # A measure at a station, not a forecast: it enters neither ``local_alert_level`` nor the weather code.
            measured_fog=(
                measured_fog(
                    visibility_read,
                    lat,
                    lon,
                    first_known(elevation_m, (weather_bundle or {}).get("place_elevation_m")),
                    now_s,
                )
                if with_fog
                else None
            ),
        )

    def _with_cloud_image(
        self,
        lat: float,
        lon: float,
        now_s: float,
        bundle: dict[str, Any],
        current: Optional[CurrentWeather],
        rain: RainNowcast,
        rain_now: Optional[RainNow],
        hours_served: Optional[int] = None,
    ) -> tuple[dict[str, Any], Optional[CurrentWeather]]:
        """The weather of a place in metropolitan France with the clouds Meteosat sees now (ADR 0134), or the very same objects when they
        do not apply. The bundle, which the caches share, is never changed: a copy is. ``hours_served``: how many hours from the one in
        progress the answer gives, ``None`` for all (EUMETSAT is named only for what the answer says)."""
        if self.cloud_image is None or not in_france_box(lat, lon) or not dry_around(rain, rain_now):
            return bundle, current
        if current is not None and not is_sky(current):  # drizzle or fog now: its clouds stay with it
            return bundle, current
        share = self.cloud_image.share(lat, lon, now_s)
        # By country: the box holds Brussels, Turin and Barcelona too.
        if share is None or "FR" not in self.vigilances.countries.countries_for_point(lat, lon):
            return bundle, current
        hours = bundle.get("hourly_all") or []
        if hours and not dry_now(hours, now_s):  # a compact answer read from Open-Meteo has none: its weather of now says enough
            return bundle, current
        if night_keeps_overcast(lat, lon, now_s, share, hours, current):
            return bundle, current
        end = math.inf if hours_served is None else (now_s // 3600 + hours_served) * 3600
        seen = [new if old.time_utc < end else old for old, new in zip(hours, hours_with(hours, share, now_s), strict=True)]
        sky = current_with(current, share) if current is not None else None
        # The light of the drawn sky (`sky_hourly`), which only the full answer has. That of `hourly` and of `/v1/points` stays the forecast's.
        light = light_with(lat, lon, hours, share, now_s) if hours_served is None else {}
        if seen == hours and sky is current and not light:
            return bundle, current
        credit = merge_credits(bundle.get("attribution"), credit_text("eumetsat_cloud_mask"))
        return {**bundle, "hourly_all": seen, "attribution": credit, **({"sky_light": light} if light else {})}, sky

    def _get_points_semaphore(self) -> asyncio.Semaphore:
        """Shared concurrency cap across concurrent ``/v1/points`` requests on the current event loop."""
        loop = asyncio.get_running_loop()
        limit = POINTS_CONCURRENCY
        current = self._points_semaphore
        if current is None or current[0] is not loop or current[1] != limit:
            sem = asyncio.Semaphore(limit)
            self._points_semaphore = (loop, limit, sem)
            return sem
        return current[2]

    async def build_points_response(
        self,
        places: Sequence[tuple[float, float]],
        hours: int = POINTS_HOURS_DEFAULT,
        days: int = POINTS_DAYS_DEFAULT,
        medium_range: bool = False,
        elevations: Optional[Sequence[Optional[int]]] = None,
    ) -> PointsResponse:
        """The weather of several places at once (``/v1/points``, ADR 0047): for each, the weather block of ``/v1/point``
        (``compact=false``), cut to what the weather icons of a map draw.

        Each place is read with ``fetch_weather_with_fallback``, the reading of ``/v1/point``: same sources, same grid, same caches,
        so a place costs what ``/v1/point`` would cost there, and nothing when a client asked it in the last minutes (two places of
        the same cell share one request, ``BaseCollector`` joins the requests in flight). At most ``POINTS_CONCURRENCY`` places are
        read at a time across concurrent requests. A place whose reading fails or takes longer than ``POINTS_TIMEOUT_S`` has no
        weather, never another's.

        ``elevations``: for each place, the altitude (m, already snapped) its weather is computed for, as ``elevation_m`` of
        ``/v1/point`` (the same reading and the same cache entries as ``/v1/point?elevation=``), or ``None`` for the cell's own.
        Such a place says its ``elevation_m``, gives the ``cloud_low_pct`` of its hours, and has the weather code of now and the rain
        of now of ``/v1/point`` there: read on the radar where its rain is measured (``measured_rain_now``, ADR 0082, 0100 and 0101).
        The clouds Meteosat sees now go to those places only (ADR 0134), as they need the radar.
        The others read as before, the model's code of now included."""
        if elevations is not None and len(elevations) != len(places):
            raise ValueError("elevations must give one altitude (or None) per place")
        heights: Sequence[Optional[int]] = elevations if elevations is not None else [None] * len(places)
        semaphore = self._get_points_semaphore()
        now_wall = clock.wall()
        now_s = int(now_wall)

        async def read(lat: float, lon: float, elevation_m: Optional[int]) -> tuple[Optional[dict[str, Any]], bool]:
            async with semaphore:
                try:
                    return await asyncio.wait_for(
                        # Without an altitude, the call of before, argument for argument.
                        self.fetch_weather_with_fallback(lat, lon, include_hourly=True)
                        if elevation_m is None
                        else self.fetch_weather_with_fallback(lat, lon, include_hourly=True, elevation_m=elevation_m),
                        timeout=POINTS_TIMEOUT_S,
                    )
                except Exception:
                    return None, False

        readings, rains = await asyncio.gather(
            asyncio.gather(*(read(lat, lon, height) for (lat, lon), height in zip(places, heights, strict=True))),
            # Whether it rains now at a place asked at an altitude, as /v1/point reads it (never fails, at most its own timeout).
            asyncio.gather(
                *(
                    measured_rain_now(self.meteofrance_radar, lat, lon, now_wall) if height is not None else _none_coro()
                    for (lat, lon), height in zip(places, heights, strict=True)
                )
            ),
        )
        out: list[PointsPlace] = []
        credits: list[Optional[str]] = []
        medium_end_utc = now_s + 168 * 3600
        for (lat, lon), height, (bundle, fallback_used), rain_now in zip(places, heights, readings, rains, strict=True):
            if not bundle:
                out.append(PointsPlace(lat=round(lat, 4), lon=round(lon, 4), elevation_m=height))
                continue
            current: Optional[CurrentWeather] = bundle.get("current")
            if height is None:
                nowcast = rain_nowcast_of(bundle, {})
            else:
                # The rain of now and the weather code of now of /v1/point?elevation= (``build_point_response``).
                nowcast = rain_nowcast_of(bundle, {}, rain_now, now_wall)
                if current is not None:
                    current = _with_measured_rain(
                        current, rain_now, forecast_step_now(nowcast.start_utc, nowcast.rate_5m_mm_h, now_wall)
                    )
                bundle = _with_rain_in_progress(bundle, current, nowcast, now_wall)
                bundle, current = self._with_cloud_image(lat, lon, now_wall, bundle, current, nowcast, rain_now, hours)
            forecast, _ = (
                split_hourly_series(list(bundle["hourly_all"]), reference_utc=now_s) if bundle.get("hourly_all") else (None, None)
            )
            hourly_list = [PointsHour.model_construct(**h.model_dump(include=POINTS_HOUR_FIELDS)) for h in (forecast or [])[:hours]]
            medium_hourly: Optional[list[PointsHour]] = None
            if medium_range and bundle.get("medium_hours"):
                last_hourly_utc = hourly_list[-1].time_utc if hourly_list else (now_s + hours * 3600)
                medium_by_time = {
                    p.time_utc: p
                    for p in bundle["medium_hours"]
                    if isinstance(p, HourlyWeatherPoint) and last_hourly_utc < p.time_utc <= medium_end_utc
                }
                medium_hourly = [
                    PointsHour.model_construct(**medium_by_time[t].model_dump(include=POINTS_HOUR_FIELDS))
                    for t in sorted(medium_by_time)
                ] or None
            credits.append(bundle.get("attribution"))
            temp_hourly = temp_hourly_of(bundle, now_s)
            daily = list(bundle.get("daily_10d") or [])[:days]
            out.append(
                PointsPlace(
                    lat=round(lat, 4),
                    lon=round(lon, 4),
                    utc_offset_s=bundle.get("utc_offset_s"),
                    weather_provider=str(bundle["provider_name"]),
                    fallback_used=fallback_used,
                    current=current,
                    rain_nowcast=nowcast if nowcast.mm_per_step is not None else None,
                    hourly=hourly_list,
                    medium_hourly=medium_hourly,
                    # The low of the night and the high of the daylight, as /v1/point: a town of a map says those of its own page.
                    daily=with_day_extremes(daily, lat, lon, bundle.get("utc_offset_s"), temp_hourly),
                    # The hour by hour temperature of /v1/point?compact=false&elevation= (``build_point_response``), for the curve
                    # of the days at a height; a place without an altitude never had it (its answer does not change).
                    temp_hourly=temp_hourly if height is not None else None,
                    elevation_m=height,
                )
            )
        return PointsResponse(server_utc=now_s, hours=hours, days=days, places=out, attribution=merge_credits(*credits))

    async def build_snapshot(
        self,
        device_type: DeviceType = DeviceType.WAVESHARE_7B,
        max_hazards: Optional[int] = None,
        compact: bool = True,
    ) -> SnapshotResponse:
        """Build the global snapshot (under 16 KiB in compact mode). The scheduler saves it to SQLite (``save_snapshot``), not the request."""
        days_per_zone = 5 if compact else MAX_FORECAST_DAYS
        limit_hazards = max_hazards or DEVICE_DEFAULT_MAX_HAZARDS.get(device_type, 15)
        zones_cfg = list(self.monitored_zones)

        weather_tasks = [
            self.fetch_weather_with_fallback(
                float(z["lat"]), float(z["lon"]), utc_offset_s=int(z["utc_offset_s"]), half_hour=False
            )
            for z in zones_cfg
        ]
        aqi_tasks = [self.get_air_quality_safe(float(z["lat"]), float(z["lon"])) for z in zones_cfg]

        with for_everyone():  # the zones of the instance: in the share of no caller
            hazard_reading, space_status, *rest = await asyncio.gather(
                self.collect_hazards_reading(),
                self.get_space_weather_safe(),
                *weather_tasks,
                *aqi_tasks,
            )
        all_hazards, sources_ok, sources_total = hazard_reading.hazards, hazard_reading.sources_ok, hazard_reading.sources_total
        zone_results = rest[: len(zones_cfg)]
        aqi_results = rest[len(zones_cfg) :]

        any_fallback = False
        without_weather = 0
        zones_out: list[ZoneWeather] = []
        zones_known = sources_ok > 0 or (self.simulation_active and bool(self.simulated_hazards))

        for idx, z_cfg in enumerate(zones_cfg):
            w_bundle, fb_used = zone_results[idx]
            any_fallback = any_fallback or (fb_used and w_bundle is not None)

            z_lat = float(z_cfg["lat"])
            z_lon = float(z_cfg["lon"])
            z_radius = float(z_cfg.get("alert_radius_km", 500.0))

            # The rule of the level of a point: GREEN only when a hazard source answered fresh; a hazard listed inside the radius raises
            # it, from a stale answer too; with no source and nothing inside, unknown (no all-clear drawn from old lists or from none).
            local_lvl: Optional[SeverityLevel] = SeverityLevel.GREEN if zones_known else None
            for h in all_hazards:
                dist = haversine_km(z_lat, z_lon, h.lat, h.lon)
                if dist <= z_radius and (local_lvl is None or SEVERITY_RANK[h.severity] > SEVERITY_RANK[local_lvl]):
                    local_lvl = h.severity

            if w_bundle is None:
                without_weather += 1
                offset = int(z_cfg["utc_offset_s"])
                zone_weather = ZoneWeather(
                    id=str(z_cfg["id"]),
                    name=str(z_cfg["name"]),
                    lat=z_lat,
                    lon=z_lon,
                    utc_offset_s=offset,
                    alert_radius_km=z_radius,
                    local_alert_level=local_lvl,
                )
            else:
                provider_offset = w_bundle.get("utc_offset_s")
                # the weather provider, and the air quality provider when its index was added to `current`
                zone_credit = merge_credits(w_bundle.get("attribution"), aqi_results[idx].attribution if aqi_results[idx] else None)
                zone_weather = ZoneWeather(
                    id=str(z_cfg["id"]),
                    name=str(z_cfg["name"]),
                    lat=z_lat,
                    lon=z_lon,
                    utc_offset_s=int(provider_offset) if provider_offset is not None else int(z_cfg["utc_offset_s"]),
                    alert_radius_km=z_radius,
                    local_alert_level=local_lvl,
                    weather_source=str(w_bundle["provider_name"]),
                    current=self._with_air_quality(w_bundle["current"], aqi_results[idx]),
                    rain_next_60m=w_bundle.get("rain_next_60m"),
                    rain_next_60m_start_utc=w_bundle.get("rain_next_60m_start_utc")
                    if w_bundle.get("rain_next_60m") is not None
                    else None,
                    rain_rate_5m_mm_h=w_bundle.get("rain_rate_5m_mm_h") if w_bundle.get("rain_next_60m") is not None else None,
                    daily_10d=list(w_bundle.get("daily_10d") or [])[:days_per_zone],
                    attribution=compact_credit(zone_credit) if compact else zone_credit,
                )
            zones_out.append(zone_weather)

        selected_hazards = all_hazards[:limit_hazards]
        if compact:  # the 16 KiB profile carries no `near_places` (docs/decisions/0008-sensitive-points.md): ask `compact=false`
            selected_hazards = [h.model_copy(update={"near_places": None}) for h in selected_hazards]

        # The counts describe the hazards listed. With no source answering fresh, those listed from the last answers of stale sources are
        # counted all the same (``hazard_sources_stale`` says those answers are old), as they raise the level of a point; with nothing
        # fresh and nothing listed the counts are unknown: no all-clear is drawn from old lists.
        hazards_known = sources_ok > 0 or bool(all_hazards) or (self.simulation_active and bool(self.simulated_hazards))
        red_count = sum(1 for h in all_hazards if h.severity == SeverityLevel.RED)
        orange_count = sum(1 for h in all_hazards if h.severity == SeverityLevel.ORANGE)
        yellow_count = sum(1 for h in all_hazards if h.severity == SeverityLevel.YELLOW)

        max_sev: Optional[SeverityLevel] = None
        if hazards_known:
            max_sev = SeverityLevel.GREEN
            if red_count > 0:
                max_sev = SeverityLevel.RED
            elif orange_count > 0:
                max_sev = SeverityLevel.ORANGE
            elif yellow_count > 0:
                max_sev = SeverityLevel.YELLOW

        global_status = GlobalStatus(
            max_severity=max_sev,
            active_red_count=red_count if hazards_known else None,
            active_orange_count=orange_count if hazards_known else None,
            active_yellow_count=yellow_count if hazards_known else None,
            hazard_sources_ok=sources_ok,
            hazard_sources_total=sources_total,
            hazard_sources_stale=list(hazard_reading.stale) or None,
            space_weather_stale=True if space_status.stale else None,
            space_weather_fetched_age_s=space_status.fetched_age_s if space_status.stale else None,
            solar_kp=space_status.solar_kp,
            solar_storm_level=space_status.solar_storm_level,
            gps_degraded=space_status.gps_degraded,
            hf_radio_blackout_risk=space_status.hf_radio_blackout_risk,
            space_weather_attribution=space_status.attribution if space_status.solar_kp is not None else None,
            weather_fallback_active=any_fallback,
            zones_without_weather=without_weather,
        )

        snapshot = SnapshotResponse(
            version="1.1",
            server_utc=int(time.time()),
            device_type=device_type,
            compact=compact,
            simulation_active=self.simulation_active,
            global_status=global_status,
            zones=zones_out,
            hazards=selected_hazards,
            disclaimer=fires_disclaimer_for(selected_hazards),
        )
        return snapshot

    async def save_snapshot(self, snapshot: SnapshotResponse) -> None:
        """Save the last valid snapshot of a display profile to SQLite, in a worker thread (the scheduler does it, not a request)."""
        try:
            await clock.run_blocking(self.storage.save_snapshot, snapshot)
        except Exception as exc:  # the snapshot is only a copy: the answer does not depend on it
            log.warning("the snapshot could not be saved: %s", exc)

    async def snapshot_answer(
        self,
        device_type: DeviceType = DeviceType.WAVESHARE_7B,
        max_hazards: Optional[int] = None,
        compact: bool = True,
        asked: bool = True,
    ) -> tuple[bytes, str]:
        """The answer of ``GET /v1/snapshot``, serialized, and its entity tag, kept ready like ``events_body`` (at most
        ``SNAPSHOT_MAX_AGE_S``, for its ``server_utc``)."""
        key = ("snapshot", device_type.value, max_hazards, compact)

        async def work() -> bytes:
            snapshot = await self.build_snapshot(device_type=device_type, max_hazards=max_hazards, compact=compact)
            if (witness := freshness.current()) is not None:
                witness.until_wall(clock.wall() + SNAPSHOT_MAX_AGE_S, "the server time is old")
            self._snapshots[key] = snapshot
            return await clock.run_blocking(lambda: to_json(snapshot, by_alias=True))

        return await self.ready_answers.get_tagged(key, self._events_state, work, asked=asked)

    def ready_snapshot(
        self, device_type: DeviceType = DeviceType.WAVESHARE_7B, max_hazards: Optional[int] = None, compact: bool = True
    ) -> Optional[SnapshotResponse]:
        """The snapshot the last answer of ``snapshot_answer`` with these parameters was made from."""
        return self._snapshots.get(("snapshot", device_type.value, max_hazards, compact))

    async def geojson_answer(self) -> tuple[bytes, str]:
        """The answer of ``GET /v1/geojson/hazards``, serialized, and its entity tag, kept ready like ``events_body``."""

        async def work() -> bytes:
            feature_collection = await self.build_geojson_feature_collection()
            return await clock.run_blocking(lambda: to_json(feature_collection, by_alias=True))

        return await self.ready_answers.get_tagged(("geojson",), self._events_state, work)

    async def warm_ready_answers(self) -> int:
        """Work out again the snapshots, GeoJSON and events visitors asked for within the last day that no longer hold."""
        return await self.ready_answers.warm() + await self.events_answers.warm()

    async def build_embedded_frame(
        self,
        device_type: DeviceType = DeviceType.WAVESHARE_7B,
        lat: Optional[float] = None,
        lon: Optional[float] = None,
        marine: bool = False,
        max_hazards: int = 12,
        spot_id: Optional[str] = None,
        wind_min_kn: float = activities_service.DEFAULT_WIND_MIN_KN,
        wind_max_kn: float = activities_service.DEFAULT_WIND_MAX_KN,
    ) -> str:
        """Build the compact text frame (``HEAD|...``, ``ZONE|...``, ``HAZ|...``, ``END|CRC32``).

        With ``spot_id`` (a surf spot) the frame also carries the ``SEA|``, ``ACT|`` and ``CRIT|`` lines of that spot's activities,
        read before anything else so that an unknown spot (``surf.UnknownSpot``) fails fast. When the swell cannot be had
        (``surf.NoSurfForecast``) the frame goes out without those lines: the weather and the alerts are not held back by the sea.
        ``wind_min_kn`` and ``wind_max_kn`` are the wind range of the kite (``ValueError`` when they do not make a range)."""
        sea: Optional[ActivitiesForecast] = None
        if spot_id is not None:
            try:
                sea = await activities_service.forecast(self.surf, self.vigilances, spot_id, 1, clock.wall(), wind_min_kn, wind_max_kn)
            except surf_service.NoSurfForecast:
                log.warning("embedded frame: no swell for spot %s, the frame goes out without its activities", spot_id)
        snapshot = await self.build_snapshot(
            device_type=device_type,
            max_hazards=max_hazards,
            compact=True,
        )
        point_resp: Optional[PointResponse] = None
        if lat is not None and lon is not None:
            point_resp = await self.build_point_response(
                lat=lat,
                lon=lon,
                marine=marine or device_type == DeviceType.MARINE,
                device_type=device_type,
                max_hazards=max_hazards,
                compact=True,
            )
        return serialize_embedded_frame(snapshot=snapshot, point=point_resp, activities=sea)

    async def build_geojson_feature_collection(self) -> GeoJSONFeatureCollection:
        """Build an IETF RFC 7946 ``FeatureCollection`` for GIS tools (MapLibre, Leaflet, QGIS).

        A hazard whose record comes from a source served stale (``HazardReading.stale_hazards``) has ``stale`` and ``fetched_age_s`` in
        its properties, and the metadata lists the stale sources (``hazard_sources_stale``); while every source answers neither is
        there, and the answer reads as it always did."""
        reading = await self.collect_hazards_reading()
        hazards = reading.hazards
        with_forecast = self.hazards_with_forecast()
        features: list[GeoJSONFeature] = []

        lons: list[float] = []
        lats: list[float] = []

        for h in hazards:
            lons.append(h.lon)
            lats.append(h.lat)
            coords = [h.lon, h.lat]
            if h.depth_km is not None:
                coords.append(h.depth_km)

            features.append(
                GeoJSONFeature(
                    id=h.id,
                    geometry=GeoJSONPointGeometry(coordinates=coords),
                    properties={
                        "category": h.category.value,
                        "severity": h.severity.value,
                        "title": h.title,
                        "source": h.source,
                        "sources": h.sources,
                        "timestamp_utc": h.timestamp_utc,
                        "value_primary": h.value_primary,
                        "value_unit": h.value_unit,
                        "depth_km": h.depth_km,
                        "tsunami_warning": h.tsunami_warning,
                        "tsunami_eta_minutes": h.tsunami_eta_minutes,
                        "nearest_zone_id": h.nearest_zone_id,
                        "nearest_zone_name": h.nearest_zone_name,
                        "distance_to_zone_km": h.distance_to_zone_km,
                        "bearing_deg": h.bearing_deg,
                        "bearing_cardinal": h.bearing_cardinal,
                        "has_forecast": h.id in with_forecast,
                        # computed by Vigie from its reference data and settings, named in `derived` (null: not worked out)
                        "near_places": None if h.near_places is None else [p.model_dump() for p in h.near_places],
                        "derived": h.derived,
                        "attribution": h.attribution,
                        **_stale_properties(reading.stale_hazards.get(h.id)),
                    },
                )
            )

        bbox = [min(lons), min(lats), max(lons), max(lats)] if lons and lats else None
        return GeoJSONFeatureCollection(
            bbox=bbox,
            metadata={
                "standard": "IETF RFC 7946 GeoJSON",
                "generated_utc": int(time.time()),
                "count": len(features),
                "simulation_active": self.simulation_active,
                "attribution": merge_credits(*(h.attribution for h in hazards)),
                "disclaimer": fires_disclaimer_for(hazards),
                **({"hazard_sources_stale": [source.model_dump() for source in reading.stale]} if reading.stale else {}),
            },
            features=features,
        )

    def _events_state(self) -> tuple[Any, ...]:
        """What an answer of ``events`` depends on besides the cache entries of the collectors (compared by identity, see ``events_cache``)."""
        simulated = self.simulated_hazards if self.simulation_active else None
        zones = self.monitored_zones
        return (
            simulated,
            len(simulated) if simulated is not None else 0,
            zones,
            len(zones),
            self.places.settings,
            self.storage,
            self.fires.recent_cached_set(),
            *self.vigilances.registry_state(),
        )

    async def events_body(
        self,
        country: Optional[str] = None,
        languages: Optional[tuple[str, ...]] = None,
        compact: bool = False,
        min_impact: Optional[int] = None,
        families: Optional[list[str]] = None,
    ) -> bytes:
        """The answer of ``events`` as the JSON of ``GET /v1/events``, kept while nothing it was made from changed (``events_cache``)."""
        return (await self.events_answer(country, languages, compact, min_impact, families))[0]

    async def events_answer(
        self,
        country: Optional[str] = None,
        languages: Optional[tuple[str, ...]] = None,
        compact: bool = False,
        min_impact: Optional[int] = None,
        families: Optional[list[str]] = None,
    ) -> tuple[bytes, str]:
        """``events_body`` and its entity tag."""
        key = (country, languages, compact, min_impact, tuple(families) if families else None)

        async def work() -> bytes:
            response = await self.events(country, languages, compact, min_impact, families)
            return await clock.run_blocking(lambda: to_json(response, by_alias=True))

        return await self.events_answers.get_tagged(key, self._events_state, work)

    async def events(
        self,
        country: Optional[str] = None,
        languages: Optional[tuple[str, ...]] = None,
        compact: bool = False,
        min_impact: Optional[int] = None,
        families: Optional[list[str]] = None,
    ) -> EventsResponse:
        """The official warnings grouped, the earthquakes in sequences and the other hazards, of a country or of the world (ADR 0012).

        Without ``country`` every country this instance serves is read (``VigilanceService.for_world``). The hazards that only the NWS
        reports are left out when the warnings of the United States are in the answer: they are the same alerts.
        """
        if country is not None:
            warnings = await self.vigilances.for_country(country, languages)
        else:
            warnings = await self.vigilances.for_world(languages)
        if (witness := freshness.current()) is not None:  # only warnings in force are in the answer: it ends with the first of them
            ends = [max(t for t in (v.ends_utc, v.expires_utc) if t is not None) for v in warnings.vigilances if v.ends_utc is not None or v.expires_utc is not None]
            if ends:
                witness.until_wall(min(ends))
        reading = await self.collect_hazards_reading()
        hazards, answered, asked = reading.hazards, reading.sources_ok, reading.sources_total
        index = self.vigilances.countries

        def _build_events_response() -> EventsResponse:
            def country_of(hazard: HazardAlert) -> Optional[str]:
                found = index.countries_for_point(hazard.lat, hazard.lon)
                return found[0] if len(found) == 1 else None

            local_hazards = hazards
            if NWS_COUNTRY in warnings.countries:
                local_hazards = [h for h in local_hazards if set(h.sources or [h.source]) != {"NOAA_NWS"}]
            if country is not None:
                local_hazards = [h for h in local_hazards if country in index.countries_for_point(h.lat, h.lon)]
            messages = [v for v in warnings.vigilances if v.source == TSUNAMI_SOURCE]
            hazard_events, joined = group_hazards(local_hazards, country_of, messages)
            warning_events = group_warnings(
                [v for v in warnings.vigilances if v.id not in joined], self.vigilances.box_of, index.name
            )
            found = sorted_events(hazard_events + warning_events)
            if min_impact is not None:
                found = [event for event in found if event.impact >= min_impact]
            if families:
                found = [event for event in found if event.family in families]
            if compact:
                found = [event.model_copy(update={"alerts": [], "hazards": []}) for event in found]
            kept_hazards = [h for event in found for h in event.hazards]
            return EventsResponse(
                server_utc=int(clock.wall()),
                query=EventsQuery(country=country, min_impact=min_impact, families=families, compact=compact),
                events=found,
                counts=count_events(found),
                coverage=warnings.coverage,
                hazard_sources_answered=answered,
                hazard_sources_total=asked,
                attribution=merge_credits(*(event.attribution for event in found)),
                disclaimer=merge_disclaimers(warnings.disclaimer, fires_disclaimer_for(kept_hazards)),
                note=EVENTS_NOTE,
                hazard_sources_stale=list(reading.stale) or None,
            )

        return await clock.run_blocking(_build_events_response)

    async def watched_points_status(self, days: Optional[int] = None) -> WatchedPointsStatus:
        """What happened near each watched point in the last ``days`` days (7 by default), and whether "nothing" can be said."""
        window_days = parse_window_days(days)
        hazards, _, _ = await self.collect_hazards_with_status()  # reads the sources now, and notes which ones answered
        now_utc = int(clock.wall())

        def _load_status_data() -> tuple[list[WatchedPoint], SourceReads, list[HazardAlert]]:
            points_list = list(self.watched_points)
            reads_state = self.source_reads()
            history_list: list[HazardAlert] = []
            if points_list:
                positions = self.storage.hazard_positions_since(now_utc - window_days * 86400)
                history_list = self.storage.hazards_by_ids(candidate_ids(points_list, positions))
            return points_list, reads_state, history_list

        points, reads, history = await clock.run_blocking(_load_status_data)
        sources = [
            WatchedSource(
                provider_id=c.provider_id,
                name=c.name,
                answered=reads.answered.get(c.provider_id, False),
                observed_since_utc=reads.run_since(c.provider_id),
            )
            for c in self.hazard_collectors()
        ]
        active = [h for h in hazards if not h.id.startswith(SIMULATED_ID_PREFIX)]
        return build_status(points, history, active, sources, now_utc, window_days)

    async def earthquakes_near(self, query: EarthquakesQuery, limit: int) -> EarthquakesResponse:
        """The earthquakes within ``query.radius_km`` of a position in the last ``query.hours`` hours, strongest first.

        The hazards are read as every other route reads them (the feeds behind their cache, so no client adds a request to a
        provider), and the history the API kept gives the earthquakes the feeds no longer list. No weather provider is asked.
        """
        hazards, _, _ = await self.collect_hazards_with_status()
        now_utc = int(clock.wall())

        def _load_quake_history() -> tuple[list[HazardAlert], SourceReads]:
            positions = self.storage.hazard_positions_since(now_utc - int(query.hours * 3600))
            history_list = self.storage.hazards_by_ids(ids_within(positions, query.lat, query.lon, query.radius_km))
            reads_state = self.source_reads()
            return history_list, reads_state

        history, reads = await clock.run_blocking(_load_quake_history)
        seismic = [self.usgs, self.emsc, *([self.emsc_regional] if self.emsc_regional_enabled else [])]
        sources = [
            WatchedSource(
                provider_id=c.provider_id,
                name=c.name,
                answered=reads.answered.get(c.provider_id, False),
                observed_since_utc=reads.run_since(c.provider_id),
            )
            for c in seismic
        ]
        credit_keys = ("usgs", "emsc", "emsc")[: len(seismic)]
        credits = [credit_text(key) for c, key in zip(seismic, credit_keys, strict=True) if reads.answered.get(c.provider_id, False)]
        return build_earthquakes(query, hazards, history, sources, now_utc, limit, merge_credits(*credits))

    def hazards_with_forecast(self) -> set[str]:
        """The ids of the hazards that have a forecast to draw (``/v1/geojson/hazards/{id}/forecast``), from the last answers read."""
        ids = {f"nhc_{storm.id}" for storm in self.nhc.last_state.storms if has_storm_forecast(storm)}
        ids.update(f"jtwc_{storm.id}" for storm in self.jtwc.last_state.storms if has_storm_forecast(storm))
        ids.update(event.hazard_id for event in self.tsunami.last_state.events if has_tsunami_forecast(event))
        return ids

    async def build_hazard_forecast(self, hazard_id: str) -> Optional[HazardForecast]:
        """The forecast of a hazard as GeoJSON; ``None`` when no hazard has this id, an empty forecast with a reason when it has none.

        A forecast drawn from the last answer of its issuer, served after it failed (a copy kept before a restart included), says
        ``stale`` with the age of that answer, as the issuer is listed among the stale sources of the hazards."""
        reading = await self.collect_hazards_reading()
        hazard = next((h for h in reading.hazards if h.id == hazard_id), None)
        if hazard is None:
            return None
        stale_ages = {source.provider: source.fetched_age_s for source in reading.stale}

        def said(forecast: HazardForecast, issuer: Any) -> HazardForecast:
            age = stale_ages.get(issuer.provider_id)
            return forecast if age is None else forecast.model_copy(update={"stale": True, "fetched_age_s": age})

        storm = self.nhc.storm_for(hazard.id)
        if storm is not None:
            return said(storm_forecast(hazard, storm), self.nhc)
        typhoon = self.jtwc.storm_for(hazard.id)
        if typhoon is not None:
            return said(
                storm_forecast(hazard, typhoon, source="JTWC", credit="jtwc", centre="the Joint Typhoon Warning Center"), self.jtwc
            )
        event = self.tsunami.event_for(hazard.id)
        if event is not None:
            return said(tsunami_forecast(hazard, event), self.tsunami)
        return empty_forecast(hazard)

    async def build_cap_feed(self) -> CAPFeedResponse:
        """Build the alert feed in the OASIS CAP 1.2 standard (the earthquakes below the world feeds, ADR 0076, are not in it)."""
        reading = await self.collect_hazards_reading()
        hazards = [h for h in reading.hazards if not is_felt_only(h)]
        now = datetime.now(timezone.utc).replace(microsecond=0)
        now_iso = now.isoformat()  # ``generated_at``: the JSON envelope of this API, not a CAP element, written as it always was

        cap_category_map: dict[HazardCategory, str] = {
            HazardCategory.EARTHQUAKE: "Geo",
            HazardCategory.TSUNAMI: "Geo",
            HazardCategory.VOLCANO: "Geo",
            HazardCategory.HURRICANE: "Met",
            HazardCategory.TORNADO: "Met",
            HazardCategory.FLOOD: "Met",
            HazardCategory.EXTREME_RAIN: "Met",
            HazardCategory.WILDFIRE: "Fire",
            HazardCategory.SOLAR_STORM: "Env",
        }

        cap_severity_map: dict[SeverityLevel, tuple[str, str, str]] = {
            SeverityLevel.RED: ("Extreme", "Immediate", "Take shelter immediately. Move away from the coast if a tsunami is possible."),
            SeverityLevel.ORANGE: ("Severe", "Expected", "Stay alert, prepare an emergency kit and follow local authority instructions."),
            SeverityLevel.YELLOW: ("Moderate", "Future", "Monitor how the situation develops."),
            SeverityLevel.GREEN: ("Minor", "Past", "No immediate action required; the event is being monitored."),
        }

        cap_alerts: list[CAPAlert] = []
        for h in hazards:
            cap_cat = cap_category_map.get(h.category, "Other")
            cap_sev, cap_urg, instruction = cap_severity_map[h.severity]
            certainty = "Observed" if len(h.sources) >= 1 else "Likely"
            event_iso = _cap_time(h.timestamp_utc)

            desc_parts = [f"{h.title}."]
            if h.value_primary is not None:
                desc_parts.append(f"Value: {h.value_primary} {h.value_unit or ''}".rstrip() + ".")
            desc_parts.append(f"Reporting sources: {', '.join(h.sources or [h.source])}.")
            if h.tsunami_warning:
                eta_str = f" (estimated ETA: about {h.tsunami_eta_minutes} min)" if h.tsunami_eta_minutes else ""
                desc_parts.append(f"TSUNAMI WARNING ACTIVE{eta_str}.")
            if h.distance_to_zone_km is not None and h.bearing_cardinal is not None:
                desc_parts.append(
                    f"Position relative to {h.nearest_zone_name or 'the target'}: "
                    f"{h.distance_to_zone_km} km, bearing {h.bearing_deg} deg ({h.bearing_cardinal})."
                )
            if h.attribution:
                desc_parts.append(f"Attribution: {h.attribution}")  # last, no full stop that could read as part of a URL

            # A hazard of a source served stale: the message is the one made from its last answer. CAP 1.2 has no status for old
            # information (``Actual`` is the status of a real event), so ``sent`` is the time of that answer (the origination of the
            # message), ``note`` says that it is repeated, and the ``stale`` and ``fetched_age_s`` parameters give its age.
            stale = reading.stale_hazards.get(h.id)
            sent = _cap_time(int(now.timestamp()) if stale is None else int(clock.wall()) - stale.fetched_age_s)
            cap_alerts.append(
                CAPAlert(
                    identifier=h.id,
                    sent=sent,
                    status="Exercise" if self.simulation_active else "Actual",
                    msgType="Alert",
                    scope="Public",
                    note=None if stale is None else (
                        f"Repeats the last answer of {stale.provider}, read at {sent}: the source has not answered since, and nothing "
                        "has confirmed this alert since then."
                    ),
                    info=[
                        CAPInfo(
                            category=cap_cat,  # type: ignore[arg-type]
                            event=h.category.value,
                            urgency=cap_urg,  # type: ignore[arg-type]
                            severity=cap_sev,  # type: ignore[arg-type]
                            certainty=certainty,  # type: ignore[arg-type]
                            effective=event_iso,
                            headline=h.title,
                            description=" ".join(desc_parts),
                            instruction=instruction,
                            parameters={
                                "value_primary": h.value_primary,
                                "value_unit": h.value_unit,
                                "tsunami_warning": h.tsunami_warning,
                                "tsunami_eta_minutes": h.tsunami_eta_minutes,
                                "sources": h.sources,
                                "bearing_deg": h.bearing_deg,
                                "bearing_cardinal": h.bearing_cardinal,
                                "attribution": h.attribution,
                                **_stale_properties(stale),
                            },
                            # The affected radius is not known: the area is the event position (radius 0).
                            area=[
                                CAPArea(
                                    areaDesc=h.title,
                                    circle=f"{h.lat:.4f},{h.lon:.4f} 0",
                                )
                            ],
                        )
                    ],
                )
            )

        return CAPFeedResponse(
            generated_at=now_iso,
            alert_count=len(cap_alerts),
            alerts=cap_alerts,
        )

    def trigger_simulation(self, req: SimulationRequest) -> SimulationResponse:
        """Start or stop a simulated scenario and record it in the history.

        Simulated alerts are always labelled: their title ends with ``(SIMULATION)``, the
        snapshot and the frame carry ``simulation_active`` and the CAP status is ``Exercise``.
        """
        now_utc = int(time.time())

        if req.scenario == SimulationScenario.CLEAR:
            self.simulation_active = False
            self.active_scenario = SimulationScenario.CLEAR
            self.simulated_hazards = []
            return SimulationResponse(
                status="cleared",
                scenario=SimulationScenario.CLEAR,
                simulation_active=False,
                injected_hazards_count=0,
                injected_hazards=[],
            )

        self.simulation_active = True
        self.active_scenario = req.scenario

        if req.scenario == SimulationScenario.MEGA_TSUNAMI_JAPAN:
            lat = req.target_lat if req.target_lat is not None else 38.10
            lon = req.target_lon if req.target_lon is not None else 142.85
            hazards = [
                HazardAlert(
                    id="sim_eq_sendai_m78",
                    category=HazardCategory.EARTHQUAKE,
                    severity=SeverityLevel.RED,
                    title="M 7.8 - Japan Trench off Sendai (SIMULATION)",
                    source="USGS+EMSC+GDACS",
                    sources=["USGS", "EMSC", "GDACS"],
                    timestamp_utc=now_utc,
                    lat=lat,
                    lon=lon,
                    value_primary=7.8,
                    value_unit="Mw",
                    depth_km=24.0,
                    tsunami_warning=True,
                ),
                HazardAlert(
                    id="sim_ts_pacific_red",
                    category=HazardCategory.TSUNAMI,
                    severity=SeverityLevel.RED,
                    title="Major tsunami warning - North-West Pacific coasts (SIMULATION)",
                    source="NOAA_NWS+GDACS",
                    sources=["NOAA_NWS", "GDACS"],
                    timestamp_utc=now_utc,
                    lat=lat - 0.15,
                    lon=lon - 0.25,
                    value_primary=6.5,
                    value_unit="m",
                    tsunami_warning=True,
                ),
            ]
        elif req.scenario == SimulationScenario.CAT5_HURRICANE_CARIBBEAN:
            lat = req.target_lat if req.target_lat is not None else 16.10
            lon = req.target_lon if req.target_lon is not None else -61.20
            hazards = [
                HazardAlert(
                    id="sim_tc_cat5_antilles",
                    category=HazardCategory.HURRICANE,
                    severity=SeverityLevel.RED,
                    title="Category 5 hurricane - approaching the Lesser Antilles (SIMULATION)",
                    source="NOAA_NWS+GDACS",
                    sources=["NOAA_NWS", "GDACS"],
                    timestamp_utc=now_utc,
                    lat=lat,
                    lon=lon,
                    value_primary=285.0,
                    value_unit="km/h",
                    tsunami_warning=False,
                )
            ]
        elif req.scenario == SimulationScenario.VOLCANO_ERUPTION_ICELAND:
            lat = req.target_lat if req.target_lat is not None else 63.98
            lon = req.target_lon if req.target_lon is not None else -22.45
            hazards = [
                HazardAlert(
                    id="sim_vo_reykjanes_red",
                    category=HazardCategory.VOLCANO,
                    severity=SeverityLevel.RED,
                    title="Explosive eruption and ash plume - Reykjanes peninsula (SIMULATION)",
                    source="GDACS+USGS_VOLCANO",
                    sources=["GDACS", "USGS_VOLCANO"],
                    timestamp_utc=now_utc,
                    lat=lat,
                    lon=lon,
                    value_primary=4.0,
                    value_unit="VEI",
                    tsunami_warning=False,
                )
            ]
        else:  # SEVERE_SQUALL_MARINE
            lat = req.target_lat if req.target_lat is not None else 47.65
            lon = req.target_lon if req.target_lon is not None else -3.50
            hazards = [
                HazardAlert(
                    id="sim_marine_squall_orange",
                    category=HazardCategory.EXTREME_RAIN,
                    severity=SeverityLevel.ORANGE,
                    title="Violent squall at sea and 5.4 m breaking swell (SIMULATION)",
                    source="Open-Meteo+NOAA_NWS",
                    sources=["Open-Meteo", "NOAA_NWS"],
                    timestamp_utc=now_utc,
                    lat=lat,
                    lon=lon,
                    value_primary=65.0,
                    value_unit="mm/h",
                    tsunami_warning=False,
                )
            ]

        self.simulated_hazards = [self._attach_nearest_monitored_zone(h) for h in hazards]
        try:
            self.storage.record_hazards(self.simulated_hazards)
        except Exception:
            pass
        return SimulationResponse(
            status="active",
            scenario=req.scenario,
            simulation_active=True,
            injected_hazards_count=len(self.simulated_hazards),
            injected_hazards=self.simulated_hazards,
        )

