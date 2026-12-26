"""The clouds of an eclipse further ahead than the hourly forecast: an ensemble forecast, then the past years (ADR 0061).

The hourly forecast the weather already requests reaches 48 hours (``EclipseHere.clouds``). An eclipse is known years ahead, and a
traveller decides days or weeks before it. Two answers, both from Open-Meteo's free API, both asked only when a client asks for one
eclipse at one place:

- **The ECMWF ensemble** (IFS ENS 0.25 degree, 51 members, about 15 days ahead): the cloud cover of each member at the hour of the
  maximum. One forecast told as sure would hide how little a cloud forecast says at 5 to 15 days; the members disagreeing *is* the
  answer. One request for the one hour (Open-Meteo's ``start_hour`` = ``end_hour``), kept 6 hours (two runs a day).
- **The past years** (the ERA5 reanalysis, 0.25 degree, the model family of the ensemble): the cloud cover of the same hours (the
  maximum's, one before, one after) of the 15 days around the same date in each of the last ``CLIMATE_YEARS`` years. One request
  with one "location" per year (Open-Meteo accepts a date range per location), kept 30 days: the past does not change.

Both give a list of cloud covers; what they say is counted by ``app/services/eclipses.py``.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

import httpx

from app.collectors.base import OPEN_METEO_CONNECTION, BaseCollector, Collected, optional_float
from app.collectors.grid import coord_str, snap_to_grid
from app.collectors.weights import DAYS_PER_CALL, VARIABLES_PER_CALL

ENSEMBLE_URL = "https://ensemble-api.open-meteo.com/v1/ensemble"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
ENSEMBLE_MODEL = "ecmwf_ifs025"
ENSEMBLE_MEMBERS = 51  # the control run and 50 perturbed members
CLIMATE_MODEL = "era5"
GRID_DEG = 0.25  # the grid of both models: a finer position would only split the cache
ENSEMBLE_TTL_S = 6 * 3600  # ECMWF runs the ensemble twice a day
CLIMATE_TTL_S = 30 * 86400  # the past years do not change
CLIMATE_YEARS = 10
CLIMATE_DAYS_AROUND = 7  # the 15 days around the date
CLIMATE_HOURS_AROUND = 1  # the hour of the maximum, one before, one after
MIN_VALUES = 10  # fewer values than this is not an answer


def _hour_text(unix_utc: int) -> str:
    return datetime.fromtimestamp(unix_utc, timezone.utc).strftime("%Y-%m-%dT%H:00")


def _same_day(year: int, month: int, day: int) -> date:
    """``year-month-day``, or the 28th of February for the 29th in a common year."""
    try:
        return date(year, month, day)
    except ValueError:
        return date(year, month, day - 1)


def climate_windows(month: int, day: int, last_year: int) -> list[tuple[str, str]]:
    """The ``(start, end)`` dates of the ``CLIMATE_YEARS`` years up to ``last_year``, ``CLIMATE_DAYS_AROUND`` days each side."""
    windows = []
    for year in range(last_year - CLIMATE_YEARS + 1, last_year + 1):
        middle = _same_day(year, month, day)
        around = timedelta(days=CLIMATE_DAYS_AROUND)
        windows.append(((middle - around).isoformat(), (middle + around).isoformat()))
    return windows


class EclipseCloudsCollector(BaseCollector[list[float]]):
    """The cloud covers (percent) of the ensemble members at one hour, or of the same hours of past years, at a place."""

    reads_a_place = True
    # The past years, one location of fifteen days a year (``call_weight``); the ensemble weighs about five.
    read_weight = round(CLIMATE_YEARS * (2 * CLIMATE_DAYS_AROUND + 1) / DAYS_PER_CALL, 4)

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id="open_meteo_eclipse_clouds",
            name="Open-Meteo Ensemble and Historical APIs (ECMWF IFS ENS, ERA5), for an eclipse",
            domain="sky",
            ttl_seconds=ENSEMBLE_TTL_S,
            timeout_seconds=15.0,
            http_client=http_client,
            connection=OPEN_METEO_CONNECTION,
        )

    def call_weight(self, params: Mapping[str, str]) -> float:
        """The weight of one request in the Open-Meteo quota (``app/collectors/weights.py``).

        The ensemble counts its members as variables: the ensemble page of Open-Meteo says that its default request (one variable,
        the 40 members of ICON) "is equivalent to 4.0 calls" (read on 2026-11-29). The past years count one location a year, each
        of 15 days.
        """
        locations = max(1, len([x for x in params.get("latitude", "").split(",") if x.strip()]))
        if params.get("models") == ENSEMBLE_MODEL:
            return round(ENSEMBLE_MEMBERS / VARIABLES_PER_CALL, 4)
        start = (params.get("start_date") or "").split(",")[0]
        end = (params.get("end_date") or "").split(",")[0]
        try:
            days = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
        except ValueError:
            days = DAYS_PER_CALL
        return round(locations * max(1.0, days / DAYS_PER_CALL), 4)

    async def fetch_ensemble(self, lat: float, lon: float, hour_utc: int) -> list[float]:
        """The cloud cover of each ensemble member at ``hour_utc`` (a whole hour) near the place."""
        s_lat, s_lon = snap_to_grid(lat, lon, GRID_DEG)
        key = f"ensemble:{coord_str(s_lat)},{coord_str(s_lon)}:{hour_utc}"
        return await self.fetch(key, kind="ensemble", lat=s_lat, lon=s_lon, hour_utc=hour_utc)

    async def fetch_climate(self, lat: float, lon: float, month: int, day: int, hour: int, last_year: int) -> list[float]:
        """The cloud covers of the same hours (UTC) around ``month-day`` in the ``CLIMATE_YEARS`` years up to ``last_year``."""
        s_lat, s_lon = snap_to_grid(lat, lon, GRID_DEG)
        key = f"climate:{coord_str(s_lat)},{coord_str(s_lon)}:{month:02d}-{day:02d}:{hour:02d}:{last_year}"
        return await self.fetch(key, kind="climate", lat=s_lat, lon=s_lon, month=month, day=day, hour=hour, last_year=last_year)

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[list[float]]:
        lat, lon = float(kwargs["lat"]), float(kwargs["lon"])
        if kwargs["kind"] == "ensemble":
            hour = _hour_text(int(kwargs["hour_utc"]))
            params = {
                "latitude": coord_str(lat),
                "longitude": coord_str(lon),
                "hourly": "cloud_cover",
                "models": ENSEMBLE_MODEL,
                "start_hour": hour,
                "end_hour": hour,
            }
            resp = await self._get(client, ENSEMBLE_URL, params=params)
            resp.raise_for_status()
            return Collected(self.parse_ensemble(resp.json(), hour), fresh_for_s=ENSEMBLE_TTL_S)
        windows = climate_windows(int(kwargs["month"]), int(kwargs["day"]), int(kwargs["last_year"]))
        params = {
            "latitude": ",".join([coord_str(lat)] * len(windows)),
            "longitude": ",".join([coord_str(lon)] * len(windows)),
            "start_date": ",".join(start for start, _ in windows),
            "end_date": ",".join(end for _, end in windows),
            "hourly": "cloud_cover",
            "models": CLIMATE_MODEL,
        }
        resp = await self._get(client, ARCHIVE_URL, params=params)
        resp.raise_for_status()
        return Collected(self.parse_climate(resp.json(), int(kwargs["hour"])), fresh_for_s=CLIMATE_TTL_S)

    @staticmethod
    def parse_ensemble(payload: dict[str, Any], hour: str) -> list[float]:
        """Every member's cloud cover at ``hour`` (``cloud_cover`` is the control run, ``cloud_cover_memberNN`` the others).

        Raises ``ValueError`` when the hour is missing or fewer than ``MIN_VALUES`` members have a value (beyond the forecast)."""
        hourly = payload.get("hourly") or {}
        times = list(hourly.get("time") or [])
        if hour not in times:
            raise ValueError(f"the ensemble has no value at {hour}")
        index = times.index(hour)
        values = [
            optional_float(series[index])
            for name, series in hourly.items()
            if name.startswith("cloud_cover") and isinstance(series, list) and index < len(series)
        ]
        found = [max(0.0, min(100.0, v)) for v in values if v is not None]
        if len(found) < MIN_VALUES:
            raise ValueError(f"the ensemble has {len(found)} members at {hour}")
        return found

    @staticmethod
    def parse_climate(payload: Any, hour: int) -> list[float]:
        """The cloud covers of the hours ``hour - 1`` to ``hour + 1`` (UTC) of every day of every year of the answer."""
        places = payload if isinstance(payload, list) else [payload]
        wanted = {(hour + step) % 24 for step in range(-CLIMATE_HOURS_AROUND, CLIMATE_HOURS_AROUND + 1)}
        found: list[float] = []
        for place in places:
            hourly = (place or {}).get("hourly") or {}
            for time_text, value in zip(hourly.get("time") or [], hourly.get("cloud_cover") or [], strict=False):
                number = optional_float(value)
                if number is not None and isinstance(time_text, str) and int(time_text[11:13]) in wanted:
                    found.append(max(0.0, min(100.0, number)))
        if len(found) < MIN_VALUES:
            raise ValueError(f"the past years have {len(found)} values")
        return found
