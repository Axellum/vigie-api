"""The maximum level of the official warnings that cover the place, the strongest earthquake near it (a layer of its own), and the
experimental, unofficial pre-alert for Turkey when its option is ticked. With the weather of the place, the rain of the next hour,
the strongest gust, the next high tide and the gap of the day's forecast maximum to the normal of the month; and two sensors in the
format of Météo-France's integration, for the cards of others (ADR 0046)."""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import UnitOfPrecipitationDepth, UnitOfSpeed, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import MAX_LEVEL_STATES, PREALERT_LEVEL_STATES
from .coordinator import VigieConfigEntry, VigieCoordinator, VigiePrealertCoordinator, VigieQuakeCoordinator
from .entity import VigieEntity, VigiePrealertEntity, VigieQuakeEntity, VigieWeatherDataEntity
from .hacf_vigilance_format import PERIODS as HACF_PERIODS
from .hacf_vigilance_format import SOURCE as HACF_SOURCE
from .hacf_vigilance_format import STATES as HACF_STATES
from .hacf_vigilance_format import PeriodView, build_period, colour_attributes
from .meteo_france_format import ALERT_STATES, alert_attributes, alert_state, next_rain_at, one_hour_forecast
from .models import build_attributes
from .normal_gap import NormalGap, normal_gap
from .prealert import build_prealert_attributes
from .quakes import build_quake_attributes
from .weather_data import (
    Gust,
    VigieWeatherCoordinator,
    next_extreme,
    rain_next_hour,
    rain_slots,
    strongest_gust,
    utc_datetime,
)

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: VigieConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    """Add the sensors of the entry."""
    runtime = entry.runtime_data
    entities: list[SensorEntity] = [
        VigieMaxLevelSensor(runtime.coordinator),
        VigieWeatherAlertSensor(runtime.coordinator),
        VigieStrongestQuakeSensor(runtime.quakes),
    ]
    # The two days of the HACF card (ADR 0086), only where Météo-France's warnings read this place: elsewhere they would stay unknown.
    if runtime.coordinator.data is not None and any(item.source == HACF_SOURCE for item in runtime.coordinator.data.coverage):
        entities += [VigieHacfVigilanceSensor(runtime.coordinator, period) for period in HACF_PERIODS]
    if runtime.prealert is not None:
        entities.append(VigiePrealertSensor(runtime.prealert))
    if runtime.weather is not None:
        entities += [
            VigieRainNextHourSensor(runtime.weather),
            VigieNextRainSensor(runtime.weather),
            VigieGustSensor(runtime.weather),
            VigieNextHighTideSensor(runtime.weather),
            VigieNormalGapSensor(runtime.weather),
        ]
    async_add_entities(entities)


def _credit(value: Any) -> str | None:
    return value if isinstance(value, str) else None


class VigieHacfVigilanceSensor(VigieEntity, SensorEntity):
    """The vigilance of Météo-France for one day (`today` or `tomorrow`), in the format of the HACF "Vigilance Météo France" integration,
    so that its card (`custom:meteo-france-vigilance-card`) draws it (ADR 0086).

    The state is the highest colour of the day (`green`, `yellow`, `orange`, `red`), unknown when it cannot be told. The attributes are
    the ones that card reads: `entry_id`, `department` and `period` to find the sensors of the same place, `department_name` for its
    title, the colour, `update_time`, the day it covers (`begin_time`, `end_time`: the card's 24-hour bar is drawn on it) and `phenomena` with the slots of each. A place is not a department: `department` is the id of
    the entry and `department_name` its title.
    """

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(HACF_STATES)
    # The detail weighs a few kilobytes and would be written to the database at every change; the history keeps the colour.
    _unrecorded_attributes = frozenset({"phenomena", "alerts"})

    def __init__(self, coordinator: VigieCoordinator, period: str) -> None:
        super().__init__(coordinator, f"vigilance_{period}")
        self._period = period
        self._attr_translation_key = f"vigilance_{period}"
        self._cache: tuple[object, PeriodView] | None = None

    @property
    def _view(self) -> PeriodView:
        data = self.coordinator.data
        if self._cache is None or self._cache[0] is not data:
            self._cache = (data, build_period(data, self._period, dt_util.get_default_time_zone()))
        return self._cache[1]

    @property
    def native_value(self) -> str | None:
        return self._view.state

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        view = self._view
        entry = self.coordinator.config_entry
        return {
            "entry_id": entry.entry_id,
            "department": entry.entry_id,
            "department_name": entry.title,
            "period": self._period,
            **colour_attributes(view.state),
            "update_time": view.update_time,
            "begin_time": view.begin_time,
            "end_time": view.end_time,
            "phenomena": list(view.phenomena),
            "alerts": [phenomenon for phenomenon in view.phenomena if phenomenon["color_id"] >= 3],
        }


class VigieRainNextHourSensor(VigieWeatherDataEntity, SensorEntity):
    """The rain of the next hour (mm), the sum of the steps of the API's rain nowcast; unknown when a step is unknown.

    In metropolitan France the steps come from Météo-France's 5-minute rain (PIAF) summed by quarter of an hour: the hour from
    the current 5-minute boundary on. Elsewhere (and in France when PIAF gives no full hour) from Open-Meteo's 15-minute
    forecast, whose first step is the quarter-hour that ended when the provider answered, so the sum starts with a quarter-hour
    already over. In the other overseas territories the API gives none (unknown); in Martinique and Guadeloupe only the
    next half hour (Météo-France's radar extended by Vigie, `horizon_minutes` 30): unknown too, the hour is not known.
    """

    _attr_translation_key = "rain_next_hour"
    _attr_device_class = SensorDeviceClass.PRECIPITATION
    _attr_native_unit_of_measurement = UnitOfPrecipitationDepth.MILLIMETERS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator: VigieWeatherCoordinator) -> None:
        super().__init__(coordinator, "rain_next_hour")

    @property
    def _nowcast(self) -> dict[str, Any]:
        nowcast = self.coordinator.data.point.get("rain_nowcast") if self.coordinator.data is not None else None
        return nowcast if isinstance(nowcast, dict) else {}

    @property
    def native_value(self) -> float | None:
        return rain_next_hour(self.coordinator.data.point) if self.coordinator.data is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The steps as the API gives them with the start of the first (`start_utc`, UTC epoch seconds) and how long they cover
        (`horizon_minutes`: 60, or 30 in Martinique and Guadeloupe), whether it expects rain within the hour, and the strongest
        rate. In metropolitan France also the twelve 5-minute rates of PIAF and the nine slots of the former Météo-France API
        (`slots`: 5 minutes for the first half hour, then 10); in Martinique and Guadeloupe the six 5-minute rates of the half
        hour, without slots; `None` elsewhere. Whether it rains now (`wet_now`) and where it comes from (`wet_now_source`:
        `radar`, measured on the latest radar image, or `forecast`), with what the radar measured (`radar_utc`, the end of its
        image; `radar_mm_h` on the place, `radar_near_mm_h` within 1 km and `radar_far_mm_h` within 5 km, the lowest rate of their
        class), ADR 0082 and 0100 of the API."""
        nowcast = self._nowcast
        point = self.coordinator.data.point if self.coordinator.data is not None else None
        return {
            "interval_minutes": nowcast.get("interval_minutes"),
            "start_utc": nowcast.get("start_utc"),
            "horizon_minutes": nowcast.get("horizon_minutes"),
            "mm_per_step": nowcast.get("mm_per_step"),
            "rain_expected_60m": nowcast.get("rain_expected_60m"),
            "max_mm_h": nowcast.get("max_mm_h"),
            "rate_5m_mm_h": nowcast.get("rate_5m_mm_h"),
            "slots": rain_slots(point),
            "wet_now": nowcast.get("wet_now"),
            "wet_now_source": nowcast.get("wet_now_source"),
            "radar_utc": nowcast.get("radar_utc"),
            "radar_mm_h": nowcast.get("radar_mm_h"),
            "radar_near_mm_h": nowcast.get("radar_near_mm_h"),
            "radar_far_mm_h": nowcast.get("radar_far_mm_h"),
        }

    @property
    def attribution(self) -> str | None:
        return _credit(self._nowcast.get("attribution"))


class VigieNextRainSensor(VigieWeatherDataEntity, SensorEntity):
    """The next rain of the hour in the format of Météo-France's integration, for the cards written for it (ADR 0046).

    The state is the start of the first part of the hour that is not dry ("Temps sec"), unknown when the whole hour is dry or
    the hour is not known. Where the API read the radar for the rain of now (ADR 0082 of the API), the first part is the radar's:
    while it rains, the state is the start of the hour. Attributes `forecast_time_ref` (the start of the hour, ISO, UTC) and `1_hour_forecast`
    (`{"0 min": "Temps sec", "5 min": "Pluie faible", ..., "55 min": ...}`, Météo-France's nine keys): in metropolitan France
    the nine slots of PIAF, elsewhere the four 15-minute steps of the forecast model spread over them.
    """

    _attr_translation_key = "next_rain"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: VigieWeatherCoordinator) -> None:
        super().__init__(coordinator, "next_rain")

    @property
    def _hour(self) -> tuple[int, dict[str, str]] | None:
        point = self.coordinator.data.point if self.coordinator.data is not None else None
        return one_hour_forecast(point, rain_slots(point))

    @property
    def native_value(self) -> datetime | None:
        hour = self._hour
        return next_rain_at(*hour) if hour is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        hour = self._hour
        if hour is None:
            return {"forecast_time_ref": None, "1_hour_forecast": None}
        return {"forecast_time_ref": utc_datetime(hour[0]).isoformat(), "1_hour_forecast": hour[1]}

    @property
    def attribution(self) -> str | None:
        nowcast = self.coordinator.data.point.get("rain_nowcast") if self.coordinator.data is not None else None
        return _credit(nowcast.get("attribution")) if isinstance(nowcast, dict) else None


class VigieGustSensor(VigieWeatherDataEntity, SensorEntity):
    """The strongest gust of the next 6 hours of the hourly forecast, or, without it, of the short-term forecast (AROME-PI, in
    France: its own horizon, under 5 hours). Unknown when neither gives a gust."""

    _attr_translation_key = "strongest_gust_next_hours"
    _attr_device_class = SensorDeviceClass.WIND_SPEED
    _attr_native_unit_of_measurement = UnitOfSpeed.KILOMETERS_PER_HOUR
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: VigieWeatherCoordinator) -> None:
        super().__init__(coordinator, "strongest_gust_next_hours")

    def _gust(self) -> Gust | None:
        return strongest_gust(self.coordinator.data.point, int(time.time())) if self.coordinator.data is not None else None

    @property
    def native_value(self) -> float | None:
        gust = self._gust()
        return gust.kmh if gust is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """When the gust is expected, which forecast it was read in, and how far that forecast goes."""
        gust = self._gust()
        if gust is None:
            return {}
        return {"at": utc_datetime(gust.at_utc).isoformat(), "forecast": gust.source, "horizon_minutes": gust.horizon_minutes}

    @property
    def attribution(self) -> str | None:
        gust = self._gust()
        point = self.coordinator.data.point if self.coordinator.data is not None else {}
        if gust is not None and gust.source == "short_term" and isinstance(point.get("short_term"), dict):
            return _credit(point["short_term"].get("attribution"))
        return _credit(point.get("weather_attribution"))


class VigieNextHighTideSensor(VigieWeatherDataEntity, SensorEntity):
    """The time of the next high water at the place (EOT20 model of the API, calculated, not an official tide table); unknown
    inland, where the API has no tide."""

    _attr_translation_key = "next_high_tide"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: VigieWeatherCoordinator) -> None:
        super().__init__(coordinator, "next_high_tide")

    def _tides(self) -> dict[str, Any] | None:
        return self.coordinator.data.tides if self.coordinator.data is not None else None

    @property
    def native_value(self) -> datetime | None:
        high = next_extreme(self._tides(), "high", int(time.time()))
        return utc_datetime(high["time_utc"]) if high is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The height of that high water and the next low water (metres, relative to the model's mean sea level)."""
        now = int(time.time())
        high, low = next_extreme(self._tides(), "high", now), next_extreme(self._tides(), "low", now)
        if high is None and low is None:
            return {}
        return {
            "height_m": high.get("height_m") if high else None,
            "next_low_tide": utc_datetime(low["time_utc"]).isoformat() if low else None,
            "next_low_height_m": low.get("height_m") if low else None,
        }

    @property
    def attribution(self) -> str | None:
        tides = self._tides()
        return _credit(tides.get("attribution")) if tides is not None else None


class VigieNormalGapSensor(VigieWeatherDataEntity, SensorEntity):
    """Today's forecast maximum at the place minus the normal maximum of the month (1991-2020) of the nearest Météo-France station
    (°C, a temperature difference). France and its overseas territories only: unknown elsewhere, when the normals are not of the
    month of the day, or when a value is missing. The attribute `verdict` says it in a word, records first (`normal_gap.py`)."""

    _attr_translation_key = "normal_gap"
    _attr_device_class = SensorDeviceClass.TEMPERATURE_DELTA
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator: VigieWeatherCoordinator) -> None:
        super().__init__(coordinator, "normal_gap")

    def _gap(self) -> NormalGap | None:
        data = self.coordinator.data
        return normal_gap(data.point, data.normals) if data is not None else None

    @property
    def native_value(self) -> float | None:
        gap = self._gap()
        return gap.gap_c if gap is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The verdict, the day forecast, the normals, the records of the month with their day, and the station."""
        gap = self._gap()
        return gap.attributes if gap is not None else {}

    @property
    def attribution(self) -> str | None:
        normals = self.coordinator.data.normals if self.coordinator.data is not None else None
        return _credit(normals.get("attribution")) if isinstance(normals, dict) else None


class VigieMaxLevelSensor(VigieEntity, SensorEntity):
    """The highest level among the warnings in force or announced for the place.

    `none` means a source answered for the place and nothing was found. The state is unknown (not `none`) when no
    source covers the place, when every covering source is unavailable, when a warning cannot be graded, and when the
    sources list warnings that cannot be placed on a map (`not_matchable`).
    """

    _attr_translation_key = "max_level"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(MAX_LEVEL_STATES)

    def __init__(self, coordinator: VigieCoordinator) -> None:
        super().__init__(coordinator, "max_level")

    @property
    def native_value(self) -> str | None:
        """`none`, `yellow`, `orange` or `red`; `None` (unknown) when it cannot be told."""
        return self.coordinator.data.max_level

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The count, the level of each phenomenon, the state of the sources and a bounded list of the warnings."""
        return build_attributes(self.coordinator.data, self.hass.config.language)


class VigieWeatherAlertSensor(VigieEntity, SensorEntity):
    """The official warnings of the place in the format of Météo-France's integration, for the cards written for it (ADR 0046).

    The state is `green`, `yellow`, `orange` or `red` (`green` where the maximum level says `none`; unknown where it is
    unknown). One attribute per phenomenon, in Météo-France's words: `{"Vent violent": "Jaune", "Orages": "Jaune"}`.
    """

    _attr_translation_key = "weather_alert"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(ALERT_STATES)

    def __init__(self, coordinator: VigieCoordinator) -> None:
        super().__init__(coordinator, "weather_alert")

    @property
    def native_value(self) -> str | None:
        return alert_state(self.coordinator.data.max_level)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return alert_attributes(self.coordinator.data.vigilances)


class VigieStrongestQuakeSensor(VigieQuakeEntity, SensorEntity):
    """The magnitude of the strongest earthquake within the radius in the last day, as its sources reported it.

    Unknown when no earthquake matches: the attribute `count` then says 0 when a seismic source answered, and is null when
    none did. It is not an official warning, and it never changes the warning entities.
    """

    _attr_translation_key = "strongest_earthquake"
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator: VigieQuakeCoordinator) -> None:
        super().__init__(coordinator, "strongest_earthquake")

    @property
    def native_value(self) -> float | None:
        """The magnitude, or `None` (unknown) when no earthquake matches."""
        data = self.coordinator.data
        strongest = data.strongest if data is not None else None
        return strongest.magnitude if strongest is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Where and when the strongest one was, the settings of the search, the sources, and a bounded list."""
        coordinator = self.coordinator
        if coordinator.data is None:
            return {}
        return build_quake_attributes(
            coordinator.data, radius_km=coordinator.radius_km, min_magnitude=coordinator.min_magnitude, hours=coordinator.hours
        )


class VigiePrealertSensor(VigiePrealertEntity, SensorEntity):
    """EXPERIMENTAL and UNOFFICIAL: the highest level of today's pre-alert in the province of Turkey the place is in.

    Levels computed by Vigie from the ECMWF forecast with thresholds of its own (a test being improved), never an official
    warning: the official warnings of Turkey are the MGM's (attribute `official_warnings_url`). Unknown when the run gave no
    level for today, and unavailable when the instance does not run the pre-alert or the place is not in Turkey.
    """

    _attr_translation_key = "experimental_prealert"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(PREALERT_LEVEL_STATES)

    def __init__(self, coordinator: VigiePrealertCoordinator) -> None:
        super().__init__(coordinator, "experimental_prealert")

    @property
    def native_value(self) -> str | None:
        """`none`, `watch`, `strong` or `severe` for today; `None` (unknown) when it cannot be told."""
        data = self.coordinator.data
        today = data.today if data is not None else None
        return today.level_word if today is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The notice, the province, the run, each day with its values and thresholds, and the link to the official warnings."""
        data = self.coordinator.data
        return build_prealert_attributes(data) if data is not None else {}
