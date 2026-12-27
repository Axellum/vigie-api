"""Real-time seismology collectors: USGS (GeoJSON) and EMSC / SeismicPortal (REST JSON).

The two sources complement each other:

- ``USGSCollector``: world reference for moment magnitudes, the PAGER alert level and the
  oceanic ``tsunami`` flag.
- ``EMSCCollector``: Euro-Mediterranean Seismological Centre (SeismicPortal), particularly
  fast in Europe, the Mediterranean, the Middle East and Asia (magnitude 4.5 and above, world).
- ``EMSCRegionalCollector``: the same service, a second request for the earthquakes people feel around the
  Mediterranean (magnitude 3 and above, last 24 hours, in a box; ADR 0076).

Duplicates between providers are merged afterwards by ``deduplicate_hazards()`` in ``geodesy.py``.
An event without a magnitude or without an event time is skipped: nothing is dated "now" or
given a default depth.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from app import clock
from app.collectors.base import BaseCollector, listed_features, optional_float
from app.models.schemas import HazardAlert, HazardCategory, SeverityLevel

MAGNITUDE_BOUNDS = (-5.0, 10.0)  # ours: the greatest earthquake recorded is 9.5 (Chile, 1960); the smallest ones are a little under 0


def _magnitude(value: Any) -> Optional[float]:
    """A magnitude, one decimal, or ``None`` when it is missing or cannot be true: a filler such as 999 would be a red alert."""
    number = optional_float(value)
    return round(number, 1) if number is not None and MAGNITUDE_BOUNDS[0] <= number <= MAGNITUDE_BOUNDS[1] else None


def _severity_from_magnitude_and_pager(
    mag: float, pager_alert: Optional[str], tsunami_flag: bool
) -> SeverityLevel:
    """Compute the unified severity from the magnitude, the USGS PAGER level and the tsunami flag."""
    pager = (pager_alert or "").strip().lower()
    if pager == "red" or mag >= 7.0 or (tsunami_flag and mag >= 6.5):
        return SeverityLevel.RED
    if pager == "orange" or mag >= 6.0 or tsunami_flag:
        return SeverityLevel.ORANGE
    if pager == "yellow" or mag >= 5.0:
        return SeverityLevel.YELLOW
    return SeverityLevel.GREEN


class USGSCollector(BaseCollector[list[HazardAlert]]):
    """Asynchronous collector of world earthquakes from USGS (GeoJSON, M4.5+, last 24 hours)."""

    FEED_URL = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson"

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id="usgs_eq",
            name="USGS Earthquake Hazards Program",
            domain="seismic",
            # 60 s: the feed is updated every minute (and sends Cache-Control: max-age=60).
            # https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php
            ttl_seconds=60,
            http_client=http_client,
        )

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> list[HazardAlert]:
        resp = await self._get(client, self.FEED_URL)
        resp.raise_for_status()
        payload = resp.json()
        return self.parse_geojson(payload)

    @staticmethod
    def parse_geojson(payload: dict[str, Any]) -> list[HazardAlert]:
        """Turn a USGS GeoJSON feed into normalized ``HazardAlert`` objects."""
        alerts: list[HazardAlert] = []
        features = listed_features(payload, "USGS earthquakes")

        for feat in features:
            try:
                props = feat.get("properties") or {}
                geom = feat.get("geometry") or {}
                coords = geom.get("coordinates") or []
                if len(coords) < 2:
                    continue

                lon = float(coords[0])
                lat = float(coords[1])
                depth = optional_float(coords[2]) if len(coords) >= 3 else None
                depth_km = None if depth is None else round(depth, 1)

                mag = _magnitude(props.get("mag"))
                if mag is None:
                    continue

                ts_ms = optional_float(props.get("time"))
                if ts_ms is None or ts_ms <= 0:
                    continue
                ts_utc = int(ts_ms / 1000.0)

                tsunami_flag = bool(int(props.get("tsunami") or 0) == 1)
                pager_alert = props.get("alert")
                severity = _severity_from_magnitude_and_pager(mag, pager_alert, tsunami_flag)

                place = str(props.get("place") or "Unknown location")
                feat_id = str(feat.get("id") or f"{lat:.2f}_{lon:.2f}_{ts_utc}")

                alerts.append(
                    HazardAlert(
                        id=f"usgs_{feat_id}",
                        category=HazardCategory.EARTHQUAKE,
                        severity=severity,
                        title=f"M {mag:.1f} - {place}",
                        source="USGS",
                        sources=["USGS"],
                        timestamp_utc=ts_utc,
                        lat=round(lat, 4),
                        lon=round(lon, 4),
                        value_primary=mag,
                        value_unit=str(props.get("magType") or "M"),
                        depth_km=depth_km,
                        tsunami_warning=tsunami_flag,
                    )
                )
            except (ValueError, TypeError, KeyError):
                continue

        if features and not alerts:  # every event of the feed is an earthquake: none read is a changed format, not a quiet day
            raise ValueError(f"USGS earthquakes: {len(features)} events, none understood")
        return alerts


class EMSCCollector(BaseCollector[list[HazardAlert]]):
    """Asynchronous collector of EMSC / SeismicPortal (Euro-Mediterranean Seismological Centre)."""

    QUERY_URL = "https://www.seismicportal.eu/fdsnws/event/1/query"
    FEED_URL = QUERY_URL + "?limit=40&minmag=4.5&format=json"

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id="emsc_seismic",
            name="EMSC / SeismicPortal (Euro-Med & Global)",
            domain="seismic",
            ttl_seconds=60,  # update rhythm not verified (the service documents none; it sends max-age=15)
            http_client=http_client,
        )

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> list[HazardAlert]:
        resp = await self._get(client, self.FEED_URL)
        resp.raise_for_status()
        payload = resp.json()
        return self.parse_geojson(payload)

    @staticmethod
    def parse_geojson(payload: dict[str, Any]) -> list[HazardAlert]:
        """Turn an EMSC / SeismicPortal GeoJSON feed into ``HazardAlert`` objects."""
        alerts: list[HazardAlert] = []
        features = listed_features(payload, "EMSC earthquakes")

        for feat in features:
            try:
                props = feat.get("properties") or {}
                geom = feat.get("geometry") or {}
                coords = geom.get("coordinates") or []
                if len(coords) < 2:
                    continue

                lon = float(coords[0])
                lat = float(coords[1])
                raw_depth = optional_float(coords[2]) if len(coords) >= 3 else None
                if raw_depth is None:
                    raw_depth = optional_float(props.get("depth"))
                depth_km = None if raw_depth is None else round(abs(raw_depth), 1)

                mag = _magnitude(props.get("mag"))
                if mag is None:
                    continue

                time_val = props.get("time")
                if isinstance(time_val, (int, float)) and not isinstance(time_val, bool):
                    ts_utc = int(time_val)
                elif isinstance(time_val, str) and time_val:
                    parsed = datetime.fromisoformat(time_val.replace("Z", "+00:00"))
                    if parsed.tzinfo is None:
                        parsed = parsed.replace(tzinfo=timezone.utc)
                    ts_utc = int(parsed.timestamp())
                else:
                    continue

                region = str(props.get("flynn_region") or props.get("place") or "Unknown region")
                unid = str(props.get("unid") or feat.get("id") or f"{lat:.2f}_{lon:.2f}_{ts_utc}")
                severity = _severity_from_magnitude_and_pager(mag, None, False)

                alerts.append(
                    HazardAlert(
                        id=f"emsc_{unid}",
                        category=HazardCategory.EARTHQUAKE,
                        severity=severity,
                        title=f"M {mag:.1f} - {region}",
                        source="EMSC",
                        sources=["EMSC"],
                        timestamp_utc=ts_utc,
                        lat=round(lat, 4),
                        lon=round(lon, 4),
                        value_primary=mag,
                        value_unit=str(props.get("magtype") or "M"),
                        depth_km=depth_km,
                        tsunami_warning=False,
                    )
                )
            except (ValueError, TypeError, KeyError):
                continue

        if features and not alerts:  # every event of the feed is an earthquake: none read is a changed format, not a quiet day
            raise ValueError(f"EMSC earthquakes: {len(features)} events, none understood")
        return alerts


# The box of the felt earthquakes (ADR 0076): metropolitan France and Corsica, Iberia, the Maghreb, Italy, the Balkans, Greece, Turkey,
# Cyprus, the Levant and the north of Egypt. A choice of ours, not a fact of the service.
REGIONAL_BOX: dict[str, str] = {"minlatitude": "27", "maxlatitude": "52", "minlongitude": "-12", "maxlongitude": "46"}
REGIONAL_WINDOW_S = 24 * 3600
# What one day of the box weighed on 2026-12-01 (5 to 8 events a day above magnitude 3, about 540 bytes each, 2.8 kB for the day):
# 200 is more than twenty times that, and an answer of that size is about 110 kB. ``orderby=time`` keeps the newest if a swarm exceeds it.
REGIONAL_LIMIT = 200
REGIONAL_DEFAULT_MIN_MAGNITUDE = 3.0
REGIONAL_MIN_MAGNITUDE_RANGE = (2.0, 4.5)  # below, the day would not fit ``REGIONAL_LIMIT``; above, the world request already says it


def emsc_regional_enabled_from_env() -> bool:
    """Whether the felt earthquakes are asked: on unless ``VIGIE_ENABLE_EMSC_REGIONAL`` is ``0`` / ``false`` / ``no`` / ``off``."""
    return os.environ.get("VIGIE_ENABLE_EMSC_REGIONAL", "1").strip().lower() not in {"0", "false", "no", "off"}


def emsc_regional_min_magnitude_from_env() -> float:
    """The smallest magnitude of the felt earthquakes (``VIGIE_EMSC_REGIONAL_MIN_MAGNITUDE``); 3.0 when unset, unreadable or out of 2.0 to 4.5."""
    raw = os.environ.get("VIGIE_EMSC_REGIONAL_MIN_MAGNITUDE", "").strip()
    try:
        value = float(raw)
    except ValueError:
        return REGIONAL_DEFAULT_MIN_MAGNITUDE
    low, high = REGIONAL_MIN_MAGNITUDE_RANGE
    return round(value, 1) if low <= value <= high else REGIONAL_DEFAULT_MIN_MAGNITUDE


class EMSCRegionalCollector(BaseCollector[list[HazardAlert]]):
    """The earthquakes of the last 24 hours around the Mediterranean from magnitude 3 (EMSC / SeismicPortal, FDSN ``query`` with a box).

    It is a source of its own (``emsc_regional``) because it is a request of its own: when it fails the world request still answers, and a
    watched point is then not called quiet (a felt earthquake could be missing). An event the two requests both list has the same
    ``unid``, so the same id; ``deduplicate_hazards`` makes it one hazard.
    """

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None, min_magnitude: Optional[float] = None) -> None:
        super().__init__(
            provider_id="emsc_regional",
            name="EMSC / SeismicPortal (felt earthquakes, Mediterranean)",
            domain="seismic",
            # 300 s: the world request (60 s) already carries the earthquakes of 4.5 and above; a felt one of 3 to 4.5 is no less useful
            # five minutes late, and the request is five times rarer. The service documents no update rhythm (it sends max-age=15).
            ttl_seconds=300,
            http_client=http_client,
        )
        self.min_magnitude = emsc_regional_min_magnitude_from_env() if min_magnitude is None else min_magnitude

    def query_params(self) -> dict[str, str]:
        """The FDSN parameters of one request: the box, the smallest magnitude, the last 24 hours, the newest first, the limit."""
        start = datetime.fromtimestamp(clock.wall() - REGIONAL_WINDOW_S, tz=timezone.utc)
        return {
            **REGIONAL_BOX,
            "minmagnitude": f"{self.min_magnitude:.1f}",
            "starttime": start.strftime("%Y-%m-%dT%H:%M:%S"),
            "orderby": "time",
            "limit": str(REGIONAL_LIMIT),
            "format": "json",
        }

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> list[HazardAlert]:
        resp = await self._get(client, EMSCCollector.QUERY_URL, params=self.query_params())
        resp.raise_for_status()
        return EMSCCollector.parse_geojson(resp.json())
