"""Hub'Eau: the height and flow of the rivers and the level of the groundwater near a place in France (OFB and BRGM, Licence Ouverte, ADR 0057).

Hub'Eau (https://hubeau.eaufrance.fr/) is the API of the French water information system, published by the Office français de la biodiversité
(OFB) and built and hosted by the BRGM. Its terms (read on 2026-11-29) put the data under the Licence Ouverte (Etalab), reuse free, commercial
included, the author of each dataset named. No quota is published; the terms ask clients to filter their requests and to compress them. No key.

**Hydrometry** (``/api/v2/hydrometrie/``, the v1 was stopped on 2025-05-05), the stations of the State's flood forecasting services and their
partners, data from the PHyC platform every 5 minutes, one month kept:

- ``referentiel/stations?latitude=&longitude=&distance=`` (km): the stations in service around the place (14 within 20 km of Nîmes).
- ``observations_tr?code_entite=a,b,c&date_debut_obs=``: the readings, height ``H`` in **millimetres** and flow ``Q`` in **litres a second**
  (raw: ``libelle_statut`` "Brute"). Several stations in one request. Slow: 3 to 10 s (48 hours of one station: 1,140 readings, 6 s).
- ``obs_elab?code_entite=&grandeur_hydro_elab=QmM``: the monthly mean flows of a station since it opened, for the "normal" of the month.

**Piezometry** (``/api/v1/niveaux_nappes/``), the groundwater wells of the ADES network (BRGM and partners):

- ``stations?bbox=&date_recherche=``: the wells that measured since a date (only a box: this API takes no distance).
- ``chroniques?code_bss=``: the daily levels since the well opened (9,979 days of Nîmes Courbessac since 1981, 840 kB raw, 63 kB as it travels
  compressed), for the level of the season.
- ``chroniques_tr?code_bss=``: the hourly raw levels of the last weeks (often newer than the daily ones by a few days).

A reading can be days or weeks old (a well of Nîmes measured last on 2026-11-03, read on 2026-11-29): the answer gives its time.
"""

from __future__ import annotations

import gzip
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from typing import Any, Optional

import httpx

from app import clock
from app.collectors.base import BaseCollector, Collected, parse_iso_utc

HYDRO_PROVIDER_ID = "hubeau_hydrometry"
PIEZO_PROVIDER_ID = "hubeau_piezometry"
HYDRO = "https://hubeau.eaufrance.fr/api/v2/hydrometrie/"
PIEZO = "https://hubeau.eaufrance.fr/api/v1/niveaux_nappes/"
STATIONS_RADIUS_KM = 20
LATEST_HOURS = 6
SERIES_HOURS = 48
WELLS_BOX_DEG = (0.25, 0.18)  # half-width in longitude and latitude: about 20 km around France's latitudes
WELL_RECENT_DAYS = 60
MAX_ROWS = 20_000

STATIONS_TTL_S = 86_400
LATEST_TTL_S = 600
SERIES_TTL_S = 900
NORMALS_TTL_S = 7 * 86_400
WELLS_TTL_S = 86_400
HISTORY_TTL_S = 86_400
RECENT_TTL_S = 3600


@dataclass(frozen=True)
class RiverStation:
    code: str
    name: str
    river: Optional[str]
    lat: float
    lon: float


@dataclass(frozen=True)
class Reading:
    t: int  # epoch seconds, UTC
    value: float  # metres (H) or cubic metres a second (Q)


@dataclass(frozen=True)
class StationReadings:
    """The readings of a station, oldest first."""

    height: list[Reading]
    flow: list[Reading]


@dataclass(frozen=True)
class Well:
    code_bss: str
    commune: Optional[str]
    name: Optional[str]
    aquifer: Optional[str]
    lat: float
    lon: float
    last_day: Optional[str]


@dataclass(frozen=True)
class WellLevel:
    t: int
    level_m: float  # height of the water above the sea (NGF), metres
    depth_m: Optional[float]  # below the ground, metres


def _rows(answer: Any) -> list[dict[str, Any]]:
    data = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(data, list):
        raise ValueError("the answer of Hub'Eau has no list of data")
    return [row for row in data if isinstance(row, dict)]


def _number(value: Any) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def parse_river_stations(answer: Any) -> list[RiverStation]:
    out: list[RiverStation] = []
    for row in _rows(answer):
        lat, lon = _number(row.get("latitude_station")), _number(row.get("longitude_station"))
        code, name = row.get("code_station"), row.get("libelle_station")
        if lat is None or lon is None or not isinstance(code, str) or not isinstance(name, str) or row.get("en_service") is False:
            continue
        river = row.get("libelle_cours_eau")
        out.append(RiverStation(code=code, name=name.strip(), river=river.strip() if isinstance(river, str) and river.strip() else None, lat=lat, lon=lon))
    return out


def parse_readings(answer: Any) -> dict[str, StationReadings]:
    """The readings by station, height in metres and flow in m³/s, oldest first; a reading without a value or a time is left out."""
    heights: dict[str, list[Reading]] = {}
    flows: dict[str, list[Reading]] = {}
    for row in _rows(answer):
        code, kind, value, when = row.get("code_station"), row.get("grandeur_hydro"), _number(row.get("resultat_obs")), parse_iso_utc(row.get("date_obs"))
        if not isinstance(code, str) or value is None or when is None:
            continue
        if kind == "H":
            heights.setdefault(code, []).append(Reading(when, value / 1000.0))
        elif kind == "Q":
            flows.setdefault(code, []).append(Reading(when, value / 1000.0))
    codes = set(heights) | set(flows)
    return {
        code: StationReadings(sorted(heights.get(code, []), key=lambda r: r.t), sorted(flows.get(code, []), key=lambda r: r.t)) for code in codes
    }


def parse_monthly_flows(answer: Any) -> dict[int, list[float]]:
    """The monthly mean flows (m³/s) of a station by month (1-12), one value a year; a month without a value is left out."""
    out: dict[int, list[float]] = {}
    for row in _rows(answer):
        day, value = row.get("date_obs_elab"), _number(row.get("resultat_obs_elab"))
        if not isinstance(day, str) or len(day) < 7 or value is None:
            continue
        out.setdefault(int(day[5:7]), []).append(value / 1000.0)
    return out


def parse_wells(answer: Any) -> list[Well]:
    out: list[Well] = []
    for row in _rows(answer):
        code, lon, lat = row.get("code_bss"), _number(row.get("x")), _number(row.get("y"))
        if not isinstance(code, str) or lat is None or lon is None:
            continue
        aquifers = row.get("noms_masse_eau_edl")
        aquifer = aquifers[0] if isinstance(aquifers, list) and aquifers and isinstance(aquifers[0], str) else None
        out.append(
            Well(
                code_bss=code,
                commune=row.get("nom_commune") if isinstance(row.get("nom_commune"), str) else None,
                name=row.get("libelle_pe") if isinstance(row.get("libelle_pe"), str) else None,
                aquifer=aquifer,
                lat=lat,
                lon=lon,
                last_day=row.get("date_fin_mesure") if isinstance(row.get("date_fin_mesure"), str) else None,
            )
        )
    return out


def parse_daily_levels(answer: Any) -> list[tuple[str, float]]:
    """The daily levels of a well (``YYYY-MM-DD``, metres NGF), oldest first."""
    out = []
    for row in _rows(answer):
        day, level = row.get("date_mesure"), _number(row.get("niveau_nappe_eau"))
        if isinstance(day, str) and len(day) >= 10 and level is not None:
            out.append((day[:10], level))
    out.sort()
    return out


def parse_recent_levels(answer: Any) -> list[WellLevel]:
    out = []
    for row in _rows(answer):
        when, level = parse_iso_utc(row.get("date_mesure")), _number(row.get("niveau_eau_ngf"))
        if when is None or level is None:
            continue
        out.append(WellLevel(t=when, level_m=level, depth_m=_number(row.get("profondeur_nappe"))))
    out.sort(key=lambda w: w.t)
    return out


def _iso_hour(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=UTC).strftime("%Y-%m-%dT%H:00:00Z")


def _json(response: httpx.Response) -> Any:
    response.raise_for_status()  # 206 (one page of several) is a success
    content = response.content
    if content[:2] == b"\x1f\x8b":
        content = gzip.decompress(content)
    return json.loads(content)


class HubEauHydrometryCollector(BaseCollector[Any]):
    """The river stations around a place, their latest readings, the 48 hours of one, and its monthly mean flows."""

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=HYDRO_PROVIDER_ID,
            name="Hub'Eau hydrometry, rivers in real time (OFB, BRGM)",
            domain="water",
            ttl_seconds=LATEST_TTL_S,
            failure_threshold=3,
            recovery_timeout_seconds=300,
            timeout_seconds=25.0,
            http_client=http_client,
        )

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[Any]:
        kind = kwargs["kind"]
        now = clock.wall()
        if kind == "stations":
            params = {
                "latitude": f"{kwargs['lat']:.3f}",
                "longitude": f"{kwargs['lon']:.3f}",
                "distance": str(STATIONS_RADIUS_KM),
                "en_service": "true",
                "format": "json",
                "size": "200",
                "fields": "code_station,libelle_station,libelle_cours_eau,longitude_station,latitude_station,en_service",
            }
            return Collected(parse_river_stations(_json(await self._get(client, HYDRO + "referentiel/stations", params=params))), STATIONS_TTL_S)
        if kind in ("latest", "series"):
            hours = LATEST_HOURS if kind == "latest" else SERIES_HOURS
            params = {
                "code_entite": ",".join(kwargs["codes"]),
                "date_debut_obs": _iso_hour(now - hours * 3600),
                "size": str(MAX_ROWS),
                "fields": "code_station,date_obs,resultat_obs,grandeur_hydro",
            }
            readings = parse_readings(_json(await self._get(client, HYDRO + "observations_tr", params=params)))
            return Collected(readings, LATEST_TTL_S if kind == "latest" else SERIES_TTL_S)
        if kind == "normals":
            params = {"code_entite": kwargs["code"], "grandeur_hydro_elab": "QmM", "size": "2000", "fields": "date_obs_elab,resultat_obs_elab"}
            return Collected(parse_monthly_flows(_json(await self._get(client, HYDRO + "obs_elab", params=params))), NORMALS_TTL_S)
        raise ValueError(f"unknown kind {kind!r}")

    async def stations(self, lat: float, lon: float) -> list[RiverStation]:
        return await self.fetch(f"stations:{lat:.2f},{lon:.2f}", kind="stations", lat=round(lat, 2), lon=round(lon, 2))

    async def latest(self, codes: list[str]) -> dict[str, StationReadings]:
        return await self.fetch("latest:" + ",".join(sorted(codes)), kind="latest", codes=sorted(codes))

    async def series(self, code: str) -> StationReadings:
        readings: dict[str, StationReadings] = await self.fetch(f"series:{code}", kind="series", codes=[code])
        return readings.get(code) or StationReadings([], [])

    async def monthly_flows(self, code: str) -> dict[int, list[float]]:
        return await self.fetch(f"normals:{code}", kind="normals", code=code)


class HubEauPiezometryCollector(BaseCollector[Any]):
    """The groundwater wells around a place that measured lately, the daily levels of one since it opened, and its newest hourly levels."""

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=PIEZO_PROVIDER_ID,
            name="Hub'Eau piezometry, groundwater levels (OFB, BRGM)",
            domain="water",
            ttl_seconds=RECENT_TTL_S,
            failure_threshold=3,
            recovery_timeout_seconds=300,
            timeout_seconds=30.0,
            http_client=http_client,
        )

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[Any]:
        kind = kwargs["kind"]
        if kind == "wells":
            lat, lon = kwargs["lat"], kwargs["lon"]
            dx, dy = WELLS_BOX_DEG
            since = (datetime.fromtimestamp(clock.wall(), tz=UTC).date() - timedelta(days=WELL_RECENT_DAYS)).isoformat()
            params = {
                "bbox": f"{lon - dx:.3f},{lat - dy:.3f},{lon + dx:.3f},{lat + dy:.3f}",
                "date_recherche": since,
                "format": "json",
                "size": "500",
                "fields": "code_bss,nom_commune,x,y,date_fin_mesure,libelle_pe,noms_masse_eau_edl",
            }
            return Collected(parse_wells(_json(await self._get(client, PIEZO + "stations", params=params))), WELLS_TTL_S)
        if kind == "history":
            params = {"code_bss": kwargs["code_bss"], "size": str(MAX_ROWS), "fields": "date_mesure,niveau_nappe_eau"}
            return Collected(parse_daily_levels(_json(await self._get(client, PIEZO + "chroniques", params=params))), HISTORY_TTL_S)
        if kind == "recent":
            params = {"code_bss": kwargs["code_bss"], "size": "48", "sort": "desc", "fields": "date_mesure,niveau_eau_ngf,profondeur_nappe"}
            return Collected(parse_recent_levels(_json(await self._get(client, PIEZO + "chroniques_tr", params=params))), RECENT_TTL_S)
        raise ValueError(f"unknown kind {kind!r}")

    async def wells(self, lat: float, lon: float) -> list[Well]:
        return await self.fetch(f"wells:{lat:.2f},{lon:.2f}", kind="wells", lat=round(lat, 2), lon=round(lon, 2))

    async def history(self, code_bss: str) -> list[tuple[str, float]]:
        return await self.fetch(f"history:{code_bss}", kind="history", code_bss=code_bss)

    async def recent(self, code_bss: str) -> list[WellLevel]:
        return await self.fetch(f"recent:{code_bss}", kind="recent", code_bss=code_bss)


@lru_cache(maxsize=512)
def _anniversary(day: date, year: int) -> date:
    """``day`` in another year; 29 February is the 28th in a year that has none."""
    try:
        return day.replace(year=year)
    except ValueError:
        return day.replace(year=year, day=28)


def season_rank(history: list[tuple[str, float]], day: date, level: float, window_days: int = 15) -> Optional[tuple[float, list[float], int, str, str]]:
    """Where ``level`` stands among the daily levels of the same season of the other years (``window_days`` either side of ``day``'s date):
    the share of them that were lower (0-1), the sorted levels, the number of years, the first and the last year. ``None`` with fewer than 10 years.

    A level belongs to the year of the nearest anniversary of ``day``, not to its calendar year: in early January, the late December just
    gone is this very season (left out, like the rest of it), and each winter counts once. The first and the last year are those the
    levels were measured in, so never a year before the well's first one."""
    values: list[float] = []
    measured: set[int] = set()
    years: set[int] = set()
    window = timedelta(days=window_days)
    for iso, value in history:
        try:
            d = date.fromisoformat(iso)
        except ValueError:
            continue
        if not date.min.year < d.year < date.max.year:  # no year before or after it
            continue
        for year in (d.year - 1, d.year, d.year + 1):
            if abs(d - _anniversary(day, year)) <= window:
                if year != day.year:
                    values.append(value)
                    years.add(year)
                    measured.add(d.year)
                break
    if len(years) < 10:
        return None
    values.sort()
    lower = sum(1 for v in values if v < level)
    return lower / len(values), values, len(years), str(min(measured)), str(max(measured))
