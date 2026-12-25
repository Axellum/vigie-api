"""Builders of answers of ``GET /v1/vigilances`` (the shape of the real one: see ``fixtures/``)."""

from __future__ import annotations

import json
from typing import Any

SERVER_UTC = 1_792_505_748
URL = "http://vigie.test:8080"

HEALTH_NO_PUSH = {"status": "ok", "version": "1.1.0", "server_utc": SERVER_UTC, "scheduler": {"running": False}}
HEALTH_PUSH = {"status": "ok", "version": "1.1.0", "server_utc": SERVER_UTC, "scheduler": {"running": True}}


def vigilance(
    identifier: str = "meteoalarm:doc-1:0-0-1",
    *,
    source: str = "meteoalarm",
    country: str | None = "FR",
    level: str | None = "YELLOW",
    phenomenon: str | None = "wind",
    original: str | None = "Wind",
    event: str | None = None,
    status: str | None = "new",
    onset: int | None = SERVER_UTC - 600,
    expires: int | None = SERVER_UTC + 3600,
    ends: int | None = None,
    area: str | None = "Haute-Corse",
    codes: tuple[tuple[str, str], ...] = (("NUTS3", "FR832"),),
    texts: list[dict[str, Any]] | None = None,
    distance_km: float | None = None,
) -> dict[str, Any]:
    """One warning as the API gives it (the fields the integration reads, and a few it ignores)."""
    shown = event if event is not None else f"{(level or 'unknown').title()} {phenomenon} warning"
    return {
        "id": identifier,
        "source": source,
        "country": country,
        "attribution": f"Source: {source}",
        "identifier": f"cap-{identifier}",
        "sent_utc": SERVER_UTC - 900,
        "effective_utc": None,
        "onset_utc": onset,
        "expires_utc": expires,
        "ends_utc": ends,
        "message_type": "Alert",
        "status": status,
        "level": level,
        "level_original": level.title() if level else None,
        "phenomenon": phenomenon,
        "phenomenon_original": original,
        "event": shown,
        "issuer": "TEST-SERVICE",
        "texts": texts
        if texts is not None
        else [
            {"language": "fr-FR", "headline": f"Vigilance {phenomenon}", "description": "d" * 400, "instruction": "i" * 400},
            {"language": "en-GB", "headline": shown, "description": "d" * 400, "instruction": "i" * 400},
        ],
        "area": {
            "description": area,
            "geocodes": [{"scheme": scheme, "value": value} for scheme, value in codes],
            "has_polygon": False,
            "localization": "geocode",
        },
        "distance_km": distance_km,
        "link": f"https://example.invalid/{identifier}",
        "web": "https://example.invalid/warnings",
        "derived": ["status", "level", "phenomenon"],
    }


def coverage(
    source: str = "meteoalarm", country: str | None = "FR", status: str = "ok", not_matchable: int | None = 0,
    age_s: int | None = 30, source_id: str | None = None
) -> dict[str, Any]:
    """One line of ``coverage``."""
    return {
        "source": source,
        "source_id": source_id,
        "country": country,
        "status": status,
        "warnings_in_feed": 10,
        "warnings_not_matchable": not_matchable,
        "feed_updated_utc": SERVER_UTC - 60,
        "fetched_age_s": age_s,
        "note": None,
    }


def response(
    vigilances: list[dict[str, Any]] | None = None,
    sources: list[dict[str, Any]] | None = None,
    *,
    attribution: str | None = "Source: Test service",
    disclaimer: str | None = None,
    note: str | None = None,
    server_utc: int = SERVER_UTC,
) -> dict[str, Any]:
    """An answer of ``GET /v1/vigilances`` for a point. By default one source answered (`ok`)."""
    return {
        "version": "1.0",
        "server_utc": server_utc,
        "query": {"lat": 45.0, "lon": 5.0, "country": None, "river_radius_km": 5.0},
        "countries": ["FR"],
        "vigilances": vigilances or [],
        "coverage": [coverage()] if sources is None else sources,
        "attribution": attribution,
        "disclaimer": disclaimer,
        "note": note,
    }


# ---- `GET /v1/earthquakes` (the shape of the real one: see `fixtures/earthquakes_*.json`)

USGS_CREDIT = "Credit: U.S. Geological Survey"
EMSC_CREDIT = "Credit: EMSC-CSEM SeismicPortal, https://www.seismicportal.eu"


def earthquake(
    identifier: str = "usgs_us7000test",
    *,
    magnitude: float = 5.1,
    time_utc: int = SERVER_UTC - 1800,
    lat: float = 45.5,
    lon: float = 5.5,
    distance_km: float = 68.0,
    sources: tuple[str, ...] = ("USGS",),
    title: str | None = None,
    depth_km: float | None = 10.0,
    tsunami: bool = False,
    listed_now: bool = True,
) -> dict[str, Any]:
    """One earthquake as the API gives it."""
    credits = {"USGS": USGS_CREDIT, "EMSC": EMSC_CREDIT}
    return {
        "id": identifier,
        "title": title if title is not None else f"M {magnitude:.1f} - 20 km N of Testville, France",
        "magnitude": magnitude,
        "magnitude_type": "mww",
        "time_utc": time_utc,
        "lat": lat,
        "lon": lon,
        "depth_km": depth_km,
        "tsunami_warning": tsunami,
        "sources": list(sources),
        "distance_km": distance_km,
        "bearing_deg": 24.0,
        "bearing_cardinal": "NE",
        "listed_now": listed_now,
        "attribution": " | ".join(credits[s] for s in sources if s in credits) or None,
    }


def earthquakes_response(
    quakes: list[dict[str, Any]] | None = None,
    *,
    answered: tuple[bool, bool] = (True, True),
    server_utc: int = SERVER_UTC,
    radius_km: float = 300.0,
    min_magnitude: float = 4.5,
    count: int | None = None,
) -> dict[str, Any]:
    """An answer of ``GET /v1/earthquakes`` around the place. By default both seismic sources answered."""
    quakes = quakes or []
    credits = [credit for credit, ok in zip((USGS_CREDIT, EMSC_CREDIT), answered, strict=True) if ok]
    return {
        "generated_utc": server_utc,
        "query": {"lat": 45.0, "lon": 5.0, "radius_km": radius_km, "min_magnitude": min_magnitude, "hours": 24.0},
        "feeds_min_magnitude": 4.5,
        "sources": [
            {"provider_id": "usgs_eq", "name": "USGS Earthquake Hazards Program", "answered": answered[0], "observed_since_utc": server_utc - 86400},
            {"provider_id": "emsc_seismic", "name": "EMSC / SeismicPortal (Euro-Med & Global)", "answered": answered[1], "observed_since_utc": server_utc - 86400},
        ],
        "count": len(quakes) if count is None else count,
        "earthquakes": quakes,
        "derived": ["distance_km", "bearing_deg", "bearing_cardinal", "listed_now"],
        "attribution": " | ".join(credits) or None,
    }


ECMWF_CREDIT = "Forecast: ECMWF IFS open data (CC BY 4.0). Unofficial pre-alert computed by Vigie, not an official warning"


def prealert_phenomenon(value: float | None = 12.0, level: int | None = 0, unit: str = "mm in 24 h") -> dict[str, Any]:
    """One phenomenon of a day of ``GET /v1/experimental/prealert``."""
    words = ("none", "watch", "strong", "severe")
    return {"value": value, "unit": unit, "level": level, "level_word": None if level is None else words[level], "thresholds": [20.0, 40.0, 100.0]}


def prealert_day(day: str, max_level: int | None, **phenomena: dict[str, Any]) -> dict[str, Any]:
    """One local day of ``GET /v1/experimental/prealert``."""
    return {"day": day, "max_level": max_level, "phenomena": phenomena}


def prealert_response(days: list[dict[str, Any]] | None = None, *, run_utc: str | None = "2026-10-25T00:00Z") -> dict[str, Any]:
    """An answer of ``GET /v1/experimental/prealert`` for a place in Istanbul (experimental, unofficial)."""
    return {
        "experimental": True,
        "official": False,
        "notice": "EXPERIMENTAL and UNOFFICIAL: a test of Vigie, being improved.",
        "province_code": "TR-34",
        "province_name": "İstanbul",
        "run_utc": run_utc,
        "days": days if days is not None else [],
        "quality": "Measured on 2026-10-25 against the orange warnings the press reported.",
        "official_warnings_url": "https://www.mgm.gov.tr/meteouyari/turkiye.aspx",
        "attribution": ECMWF_CREDIT,
        "derived": ["value", "level", "level_word", "thresholds", "max_level"],
    }


def hourly(start_utc: int, rows: list[tuple[float | None, float | None, float | None, int | None, bool | None]]) -> list[dict[str, Any]]:
    """Hours of ``/v1/point?compact=false`` (``hourly``, API ADR 0040) from the hour of ``start_utc``: one row per hour,
    ``(temp_c, wind_gust_kmh, precipitation_mm, weather_code, is_day)``; every other field unknown, as a provider that does not
    give it."""
    first = start_utc - start_utc % 3600
    fields = (
        "feels_like_c", "dew_point_c", "precipitation_probability_pct", "precipitation_probability_3h_pct", "wind_kmh", "wind_deg",
        "cloud_cover_pct", "cloud_low_pct", "cloud_mid_pct", "cloud_high_pct", "pressure_hpa", "uv_index", "shortwave_wm2", "freezing_level_m",
    )
    return [
        {
            "time_utc": first + 3600 * index,
            "temp_c": temp,
            "precipitation_mm": rain,
            "wind_gust_kmh": gust,
            "weather_code": code,
            "is_day": is_day,
            **dict.fromkeys(fields),
        }
        for index, (temp, gust, rain, code, is_day) in enumerate(rows)
    ]


FOREST_FIRE_CREDIT = "Source: Météo-France, Météo des forêts (https://portail-api.meteofrance.fr, Licence Ouverte 2.0)"
FOREST_FIRE_WORDS = {1: "low", 2: "moderate", 3: "high", 4: "very high"}


def forest_fire(
    day1: int | None = 2, day2: int | None = 1, *, reference_time: str | None = "2026-11-22T14:50:05Z", status: str = "available"
) -> dict[str, Any]:
    """An answer of ``/v1/forest-fire`` in season. The default levels are those of the sample Météo-France published for the Aude
    on 22/05/2024 (2 then 1), the date moved to the day of the recorded answers; out of season use the recorded file."""

    def level(value: int | None) -> dict[str, Any] | None:
        return None if value is None else {"level": value, "label": FOREST_FIRE_WORDS[value]}

    return {
        "status": status,
        "lat": 43.213,
        "lon": 2.3491,
        "department": {"code": "11", "name": "Aude"},
        "reference_time": reference_time,
        "day1": level(day1),
        "day2": level(day2),
        "checked_at_utc": SERVER_UTC,
        "note": None,
        "attribution": FOREST_FIRE_CREDIT,
    }


# The fresh snow of the days of a station (cm), as the sketch of the Mountain page shows them; None after the 7th day.
STATION_SNOW = [15.0, 8.0, 0.0, 0.0, 20.0, 2.0, 0.0]


def station_point(point: dict[str, Any], elevation_m: int | None, shift_c: float, *, freezing: bool = True) -> dict[str, Any]:
    """A recorded answer of ``/v1/point?compact=false`` as asked at ``elevation_m`` (``GET /v1/point?elevation=``, not recorded
    yet): its temperatures moved by ``shift_c``, the freezing level of its hours (1 500 m, then 10 m higher each hour) and the
    fresh snow of its days (``STATION_SNOW``). The rest stays as it came."""
    raw = json.loads(json.dumps(point))
    raw["coordinates"]["elevation_m"] = elevation_m
    for index, hour in enumerate(raw.get("hourly") or []):
        if isinstance(hour.get("temp_c"), (int, float)):
            hour["temp_c"] = round(hour["temp_c"] + shift_c, 1)
        hour["freezing_level_m"] = 1500 + 10 * index if freezing else None
    for index, day in enumerate(raw.get("daily") or []):
        for key in ("tmax", "tmin"):
            if isinstance(day.get(key), (int, float)):
                day[key] = round(day[key] + shift_c, 1)
        day["snowfall_cm"] = STATION_SNOW[index] if index < len(STATION_SNOW) else None
    return raw


# The rain of now read between two reads of the weather (``GET /v1/rain/soon``, ADR 0063 and 0082 of the API).
RAIN_SOON_STEPS = (
    "source",
    "start_utc",
    "interval_minutes",
    "horizon_minutes",
    "max_mm_h",
    "wet_now",
    "wet_now_source",
    "rain_starts_utc",
    "rain_ends_utc",
    "radar_utc",
    "radar_mm_h",
    "radar_near_mm_h",
    "radar_far_mm_h",
)
RAIN_SOON_DERIVED = [
    "wet_now",
    "wet_now_source",
    "rain_starts_utc",
    "rain_ends_utc",
    "max_mm_h",
    "radar_mm_h",
    "radar_near_mm_h",
    "radar_far_mm_h",
]


def rain_soon_place(
    at: int,
    *,
    wet: bool = True,
    at_mm_h: float = 4.0,
    near_mm_h: float = 4.0,
    far_mm_h: float | None = 4.0,
    rates: list[float] | None = None,
    source: str = "radar",
    status: str = "ok",
) -> dict[str, Any]:
    """A place of ``/v1/rain/soon`` read at ``at`` (UTC epoch seconds): by default the radar measures 4 mm/h on it in its image of
    the 5 minutes just over, which PIAF did not forecast (its twelve steps are dry; ``rates``: other steps). ``source`` `forecast`:
    no radar image read."""
    if status != "ok":  # `outside`, or `unknown`: a place the sources cannot give now
        return {"lat": 45.0, "lon": 5.0, "status": status, **dict.fromkeys(RAIN_SOON_STEPS), "rate_5m_mm_h": []}
    boundary = at // 300 * 300
    radar = source == "radar"
    return {
        "lat": 45.0,
        "lon": 5.0,
        "status": "ok",
        "source": "meteofrance_piaf",
        "start_utc": boundary,
        "interval_minutes": 5,
        "horizon_minutes": 60,
        "rate_5m_mm_h": [0.0] * 12 if rates is None else rates,
        "max_mm_h": 0.0 if rates is None else max(rates),
        "wet_now": wet,
        "wet_now_source": source,
        "rain_starts_utc": boundary if wet else None,
        "rain_ends_utc": None,
        "radar_utc": boundary if radar else None,
        "radar_mm_h": at_mm_h if radar else None,
        "radar_near_mm_h": near_mm_h if radar else None,
        "radar_far_mm_h": far_mm_h if radar else None,
    }


def rain_soon(at: int, **place: Any) -> dict[str, Any]:
    """The answer of ``/v1/rain/soon`` made at ``at`` for one place (``rain_soon_place``)."""
    return {
        "generated_utc": at,
        "count": 1,
        "wet_rate_mm_h": 0.7,
        "radar_wet_at_mm_h": 0.1,
        "radar_wet_near_mm_h": 0.5,
        "radar_near_m": 1000,
        "radar_wet_far_mm_h": 0.5,
        "radar_far_m": 5000,
        "forecast_wet_now_mm_h": 0.1,
        "places": [rain_soon_place(at, **place)],
        "derived": RAIN_SOON_DERIVED,
        "note": "The rain of the next minutes at each place, every 5 minutes.",
        "attribution": None if place.get("status", "ok") != "ok" else "Rain of the next hour: Météo-France PIAF",
    }
