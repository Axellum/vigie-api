"""A one-year bench of the forecast Vigie serves against the models it could serve, verified on observed weather.

Questions (December 2026): where does the forecast of ``/v1/point`` stand against Meteo-France's models, Open-Meteo's
``best_match``, ECMWF (IFS 9 km and the AIFS), NOAA's GFS and the other global models, in France first, then in Europe and
the world? Would a simple correction, or the mean of several models, do better? The report is
``docs/measurements/forecast-bench-2026-12.md``; the results are ``docs/measurements/forecast-bench-2026-12-results.json.gz``.

Each step can be restarted and none asks twice for what it already has::

    python tools/bench_forecasts.py select-france --cache DIR   # the Meteo-France stations, from the hourly files (no Open-Meteo)
    python tools/bench_forecasts.py fetch-obs --cache DIR       # the METAR of the airports (IEM) and their positions
    python tools/bench_forecasts.py plan --cache DIR            # what the forecasts weigh, and what is left to ask
    python tools/bench_forecasts.py fetch-forecasts --cache DIR # the forecasts, under a daily ceiling; run it again the next day
    python tools/bench_forecasts.py score --cache DIR           # the scores, from the cache only

**What "Vigie" is here.** The forecast of ``/v1/point`` is rebuilt from the same models, as the code of December 2026 chooses
them: in the box of metropolitan France and Corsica (``in_france_box``), ``meteofrance_seamless`` (AROME HD, then ARPEGE
Europe, ADR 0028) for today and the next three days, then ``best_match``; elsewhere ``best_match`` (Vigie asks its own
Open-Meteo instance, built from the same open data; the public archive stands for it). Gusts come from ``best_match`` everywhere
(``meteofrance_seamless`` has none in the archive). What the API served on a given morning is not archived: a daily collection of
the served forecast is another, prospective, step.

**Leads.** The Previous Runs API (https://open-meteo.com/en/docs/previous-runs-api) gives, for every hour, what each model
predicted 24 h x N earlier (``temperature_2m_previous_day3``): a day at lead N mixes the runs of about 24 x N hours before each
of its hours. Leads 1, 2, 3 and 5. The archive has no daily variables: the daily quantities are folded from the hours.

**Observations.** France: the hourly climatological files of Meteo-France (``BASE/HOR``, Licence Ouverte 2.0), which carry the
maximum and minimum temperature of each hour (TX, TN), the rain of the hour (RR1), the 10-minute mean wind at the hour (FF) and the
strongest gust of the hour (FXI). Elsewhere: the routine METAR of airports archived by the Iowa Environmental Mesonet (public
domain), with the cloud layers; rain only at the airports of the United States (``p01i``; elsewhere it is not a measure).

**Days.** The local calendar day of the point (00 to 24 h in its time zone, as the API folds its daily values); an hourly value
labels the hour that ends at its time, so a day takes the labels in ``(start, end]``.

**Budget.** Every request to Open-Meteo is written to a ledger with its weight (``app/collectors/weights.py``) BEFORE it leaves.
The tool refuses a request that would pass ``--minute-cap``, ``--hour-cap`` or ``--day-cap`` weighted calls over the last
minute, hour or 24 hours (the free API allows 600, 5,000 and 10,000 for an address, which other programs may share), and stops
on HTTP 429. Run ``fetch-forecasts`` again later (a scheduled task every few hours does it): it only asks what is missing.

The pure parts (weights, windows, folding, the rule of Vigie, the scores, the cross-validated corrections) are tested without
network by ``tests/test_bench_forecasts.py``.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import sys
import time
import zlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

import httpx
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from app.collectors.meteofrance_weather import in_france_box  # noqa: E402
from app.collectors.weights import open_meteo_weight  # noqa: E402

UTC = timezone.utc
USER_AGENT = "vigie-api bench_forecasts (personal project)"
PREVIOUS_RUNS_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
MF_HOR_URL = "https://meteofrance.s3.sbg.io.cloud.ovh.net/data/synchro_ftp/BASE/HOR/H_{dept}_latest-2025-2026.csv.gz"
IEM_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"

# The scored days, fixed before the first score: one year, two winters' ends included (21 December 2025 is a Sunday).
FIRST_DAY = date(2025, 12, 22)
LAST_DAY = date(2026, 12, 20)
LEADS = (1, 2, 3, 5)

# The models asked by their name. ``ecmwf_ifs`` is ECMWF's 9 km model (in the archive from about December 2025),
# ``ecmwf_aifs025_single`` its machine-learning model; ``meteofrance_seamless`` is asked only in the box of France.
MODELS = (
    "best_match",
    "meteofrance_seamless",
    "ecmwf_ifs",
    "ecmwf_aifs025_single",
    "gfs_seamless",
    "icon_seamless",
    "ukmo_seamless",
    "gem_seamless",
)
# Gusts are asked only of the models that have them in the archive (tested on 2025-12-15: neither meteofrance_seamless
# nor ECMWF), and only where gusts are observed (the Meteo-France stations).
GUST_MODELS = ("best_match", "gfs_seamless", "icon_seamless", "ukmo_seamless", "gem_seamless")
VIGIE = "vigie"
MEAN = "mean_of_models"
VIGIE_LINEAR = "vigie_linear"
MODELS_LINEAR = "models_linear"
COMPETITORS = (VIGIE, *MODELS, MEAN, VIGIE_LINEAR, MODELS_LINEAR)
MIN_MODELS_FOR_MEAN = 4
MF_LEADS = 3  # Vigie serves meteofrance_seamless for today and the three next days in the box of France

# Daily quantities (folded over the local day) and hourly ones (scored hour by hour, averaged per day).
DAILY = ("tx", "tn", "rr", "wmax", "gust")
HOURLY = ("t", "ff", "cloud")
QUANTITY_LABEL = {
    "tx": "daily maximum temperature (degC)",
    "tn": "daily minimum temperature (degC)",
    "rr": "daily precipitation (mm)",
    "wmax": "daily maximum of the hourly mean wind (m/s)",
    "gust": "daily strongest gust (m/s)",
    "t": "hourly temperature (degC)",
    "ff": "hourly mean wind (m/s)",
    "cloud": "hourly cloud cover (oktas)",
}
RAIN_EVENT_MM = 1.0
MIN_DAY_COVERAGE = 0.9

GROUPS = ("FR", "FR_AIRPORT", "EUROPE", "WORLD")
STATIONS_PER_DEPARTMENT = 2
MOUNTAIN_ALT_M = 800.0
EXTRA_MOUNTAIN_STATIONS = 20

BOOTSTRAP_RESAMPLES = 1000
BOOTSTRAP_BLOCK_DAYS = 7
BOOTSTRAP_SEED = 20261222
CV_STATION_FOLDS = 5

KNOT_TO_MS = 0.514444
INCH_TO_MM = 25.4

# ---------------------------------------------------------------------------------------------------------------------
# Points
# ---------------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Point:
    """A station: Meteo-France (``source == "mf"``, key = NUM_POSTE) or an airport of the IEM archive (``"iem"``)."""

    key: str
    name: str
    group: str
    region: str
    lat: float
    lon: float
    alt: float
    tz: str
    source: str
    dept: str = ""

    @property
    def in_mf_box(self) -> bool:
        return bool(in_france_box(self.lat, self.lon))


# Airports: (IEM identifier, name, group, region, time zone). Their positions and altitudes are read in the IEM answer.
# The United States use the three-letter identifier of the IEM; their METAR carry the hourly rain.
AIRPORTS: tuple[tuple[str, str, str, str, str], ...] = (
    # France, for the cloud cover (no Meteo-France station measures it every hour).
    ("LFPG", "Paris-Charles de Gaulle", "FR_AIRPORT", "France", "Europe/Paris"),
    ("LFLL", "Lyon-Saint Exupery", "FR_AIRPORT", "France", "Europe/Paris"),
    ("LFML", "Marseille-Provence", "FR_AIRPORT", "France", "Europe/Paris"),
    ("LFMN", "Nice-Cote d'Azur", "FR_AIRPORT", "France", "Europe/Paris"),
    ("LFRB", "Brest-Bretagne", "FR_AIRPORT", "France", "Europe/Paris"),
    ("LFST", "Strasbourg-Entzheim", "FR_AIRPORT", "France", "Europe/Paris"),
    ("LFBO", "Toulouse-Blagnac", "FR_AIRPORT", "France", "Europe/Paris"),
    ("LFBD", "Bordeaux-Merignac", "FR_AIRPORT", "France", "Europe/Paris"),
    ("LFQQ", "Lille-Lesquin", "FR_AIRPORT", "France", "Europe/Paris"),
    ("LFKB", "Bastia-Poretta", "FR_AIRPORT", "France", "Europe/Paris"),
    ("LFRN", "Rennes-Saint Jacques", "FR_AIRPORT", "France", "Europe/Paris"),
    ("LFLC", "Clermont-Ferrand", "FR_AIRPORT", "France", "Europe/Paris"),
    # Europe.
    ("EGLL", "London Heathrow", "EUROPE", "West", "Europe/London"),
    ("EGCC", "Manchester", "EUROPE", "West", "Europe/London"),
    ("EGPH", "Edinburgh", "EUROPE", "North", "Europe/London"),
    ("EGAA", "Belfast", "EUROPE", "West", "Europe/London"),
    ("EIDW", "Dublin", "EUROPE", "West", "Europe/Dublin"),
    ("EICK", "Cork", "EUROPE", "West", "Europe/Dublin"),
    ("LEMD", "Madrid-Barajas", "EUROPE", "South", "Europe/Madrid"),
    ("LEBL", "Barcelona", "EUROPE", "South", "Europe/Madrid"),
    ("LEZL", "Sevilla", "EUROPE", "South", "Europe/Madrid"),
    ("LEBB", "Bilbao", "EUROPE", "South", "Europe/Madrid"),
    ("LEPA", "Palma de Mallorca", "EUROPE", "South", "Europe/Madrid"),
    ("LEMG", "Malaga", "EUROPE", "South", "Europe/Madrid"),
    ("LPPT", "Lisbon", "EUROPE", "South", "Europe/Lisbon"),
    ("LPPR", "Porto", "EUROPE", "South", "Europe/Lisbon"),
    ("LIRF", "Rome-Fiumicino", "EUROPE", "South", "Europe/Rome"),
    ("LIMC", "Milan-Malpensa", "EUROPE", "South", "Europe/Rome"),
    ("LIPZ", "Venice", "EUROPE", "South", "Europe/Rome"),
    ("LICC", "Catania", "EUROPE", "South", "Europe/Rome"),
    ("LIBD", "Bari", "EUROPE", "South", "Europe/Rome"),
    ("EDDF", "Frankfurt", "EUROPE", "Central", "Europe/Berlin"),
    ("EDDM", "Munich", "EUROPE", "Central", "Europe/Berlin"),
    ("EDDH", "Hamburg", "EUROPE", "Central", "Europe/Berlin"),
    ("EDDB", "Berlin-Brandenburg", "EUROPE", "Central", "Europe/Berlin"),
    ("EDDL", "Dusseldorf", "EUROPE", "Central", "Europe/Berlin"),
    ("EDDS", "Stuttgart", "EUROPE", "Central", "Europe/Berlin"),
    ("EHAM", "Amsterdam-Schiphol", "EUROPE", "West", "Europe/Amsterdam"),
    ("EBBR", "Brussels", "EUROPE", "West", "Europe/Brussels"),
    ("ELLX", "Luxembourg", "EUROPE", "Central", "Europe/Luxembourg"),
    ("LSZH", "Zurich", "EUROPE", "Central", "Europe/Zurich"),
    ("LSGG", "Geneva", "EUROPE", "Central", "Europe/Zurich"),
    ("LOWW", "Vienna", "EUROPE", "Central", "Europe/Vienna"),
    ("LOWI", "Innsbruck", "EUROPE", "Central", "Europe/Vienna"),
    ("EKCH", "Copenhagen", "EUROPE", "North", "Europe/Copenhagen"),
    ("ENGM", "Oslo-Gardermoen", "EUROPE", "North", "Europe/Oslo"),
    ("ENBR", "Bergen", "EUROPE", "North", "Europe/Oslo"),
    ("ENTC", "Tromso", "EUROPE", "North", "Europe/Oslo"),
    ("ESSA", "Stockholm-Arlanda", "EUROPE", "North", "Europe/Stockholm"),
    ("ESGG", "Gothenburg", "EUROPE", "North", "Europe/Stockholm"),
    ("EFHK", "Helsinki", "EUROPE", "North", "Europe/Helsinki"),
    ("EFRO", "Rovaniemi", "EUROPE", "North", "Europe/Helsinki"),
    ("EPWA", "Warsaw", "EUROPE", "East", "Europe/Warsaw"),
    ("EPKK", "Krakow", "EUROPE", "East", "Europe/Warsaw"),
    ("LKPR", "Prague", "EUROPE", "Central", "Europe/Prague"),
    ("LZIB", "Bratislava", "EUROPE", "East", "Europe/Bratislava"),
    ("LHBP", "Budapest", "EUROPE", "East", "Europe/Budapest"),
    ("LJLJ", "Ljubljana", "EUROPE", "Central", "Europe/Ljubljana"),
    ("LDZA", "Zagreb", "EUROPE", "East", "Europe/Zagreb"),
    ("LDSP", "Split", "EUROPE", "South", "Europe/Zagreb"),
    ("LROP", "Bucharest", "EUROPE", "East", "Europe/Bucharest"),
    ("LBSF", "Sofia", "EUROPE", "East", "Europe/Sofia"),
    ("LGAV", "Athens", "EUROPE", "South", "Europe/Athens"),
    ("LGTS", "Thessaloniki", "EUROPE", "South", "Europe/Athens"),
    ("LYBE", "Belgrade", "EUROPE", "East", "Europe/Belgrade"),
    ("BIKF", "Keflavik", "EUROPE", "North", "Atlantic/Reykjavik"),
    ("EETN", "Tallinn", "EUROPE", "North", "Europe/Tallinn"),
    ("EVRA", "Riga", "EUROPE", "North", "Europe/Riga"),
    ("EYVI", "Vilnius", "EUROPE", "East", "Europe/Vilnius"),
    ("LTFM", "Istanbul", "EUROPE", "East", "Europe/Istanbul"),
    ("LCLK", "Larnaca", "EUROPE", "South", "Asia/Nicosia"),
    ("LMML", "Malta", "EUROPE", "South", "Europe/Malta"),
    # World.
    ("JFK", "New York JFK", "WORLD", "North America", "America/New_York"),
    ("ORD", "Chicago O'Hare", "WORLD", "North America", "America/Chicago"),
    ("LAX", "Los Angeles", "WORLD", "North America", "America/Los_Angeles"),
    ("DEN", "Denver", "WORLD", "North America", "America/Denver"),
    ("MIA", "Miami", "WORLD", "North America", "America/New_York"),
    ("SEA", "Seattle", "WORLD", "North America", "America/Los_Angeles"),
    ("DFW", "Dallas-Fort Worth", "WORLD", "North America", "America/Chicago"),
    ("ATL", "Atlanta", "WORLD", "North America", "America/New_York"),
    ("PHX", "Phoenix", "WORLD", "North America", "America/Phoenix"),
    ("MSP", "Minneapolis", "WORLD", "North America", "America/Chicago"),
    ("CYYZ", "Toronto Pearson", "WORLD", "North America", "America/Toronto"),
    ("CYVR", "Vancouver", "WORLD", "North America", "America/Vancouver"),
    ("CYUL", "Montreal", "WORLD", "North America", "America/Toronto"),
    ("MMMX", "Mexico City", "WORLD", "Latin America", "America/Mexico_City"),
    ("TJSJ", "San Juan (Puerto Rico)", "WORLD", "Latin America", "America/Puerto_Rico"),
    ("TFFF", "Fort-de-France (Martinique)", "WORLD", "Latin America", "America/Martinique"),
    ("SBGR", "Sao Paulo-Guarulhos", "WORLD", "Latin America", "America/Sao_Paulo"),
    ("SCEL", "Santiago", "WORLD", "Latin America", "America/Santiago"),
    ("SAEZ", "Buenos Aires-Ezeiza", "WORLD", "Latin America", "America/Argentina/Buenos_Aires"),
    ("SKBO", "Bogota", "WORLD", "Latin America", "America/Bogota"),
    ("SPJC", "Lima", "WORLD", "Latin America", "America/Lima"),
    ("GMMN", "Casablanca", "WORLD", "Africa", "Africa/Casablanca"),
    ("DAAG", "Algiers", "WORLD", "Africa", "Africa/Algiers"),
    ("DTTA", "Tunis", "WORLD", "Africa", "Africa/Tunis"),
    ("HECA", "Cairo", "WORLD", "Africa", "Africa/Cairo"),
    ("FAOR", "Johannesburg", "WORLD", "Africa", "Africa/Johannesburg"),
    ("HKJK", "Nairobi", "WORLD", "Africa", "Africa/Nairobi"),
    ("DNMM", "Lagos", "WORLD", "Africa", "Africa/Lagos"),
    ("GOBD", "Dakar", "WORLD", "Africa", "Africa/Dakar"),
    ("FMEE", "Saint-Denis (Reunion)", "WORLD", "Africa", "Indian/Reunion"),
    ("OMDB", "Dubai", "WORLD", "Asia", "Asia/Dubai"),
    ("LLBG", "Tel Aviv", "WORLD", "Asia", "Asia/Jerusalem"),
    ("RJTT", "Tokyo Haneda", "WORLD", "Asia", "Asia/Tokyo"),
    ("RKSI", "Seoul-Incheon", "WORLD", "Asia", "Asia/Seoul"),
    ("VHHH", "Hong Kong", "WORLD", "Asia", "Asia/Hong_Kong"),
    ("WSSS", "Singapore", "WORLD", "Asia", "Asia/Singapore"),
    ("VTBS", "Bangkok", "WORLD", "Asia", "Asia/Bangkok"),
    ("VIDP", "Delhi", "WORLD", "Asia", "Asia/Kolkata"),
    ("ZBAA", "Beijing", "WORLD", "Asia", "Asia/Shanghai"),
    ("YSSY", "Sydney", "WORLD", "Oceania", "Australia/Sydney"),
    ("YMML", "Melbourne", "WORLD", "Oceania", "Australia/Melbourne"),
    ("NZAA", "Auckland", "WORLD", "Oceania", "Pacific/Auckland"),
    ("NWWW", "Noumea (New Caledonia)", "WORLD", "Oceania", "Pacific/Noumea"),
)


def france_region(lat: float, lon: float, alt: float) -> str:
    """A coarse region of metropolitan France, fixed before scoring: mountain above 800 m, else a quarter of the country."""
    if alt >= MOUNTAIN_ALT_M:
        return "Mountain"
    north = lat >= 46.5
    west = lon < 2.5
    return ("North" if north else "South") + ("-west" if west else "-east")


def points_path(cache: Path) -> Path:
    return cache / "points.json"


def load_points(cache: Path) -> list[Point]:
    path = points_path(cache)
    if not path.exists():
        return []
    return [Point(**row) for row in json.loads(path.read_text(encoding="utf-8"))]


def save_points(cache: Path, points: Sequence[Point]) -> None:
    rows = sorted((asdict(p) for p in points), key=lambda r: (GROUPS.index(r["group"]), r["key"]))
    points_path(cache).write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------------------------------------------------------------
# Days and hours
# ---------------------------------------------------------------------------------------------------------------------


def request_first_day() -> date:
    return FIRST_DAY - timedelta(days=1)  # a local day east of Greenwich starts the UTC day before


def request_last_day() -> date:
    return LAST_DAY + timedelta(days=1)  # and west of it ends the UTC day after


def hour_axis() -> list[datetime]:
    """The UTC hours of the arrays: from 00 UTC of the first requested day to 23 UTC of the last."""
    start = datetime.combine(request_first_day(), datetime.min.time(), tzinfo=UTC)
    count = ((request_last_day() - request_first_day()).days + 1) * 24
    return [start + timedelta(hours=i) for i in range(count)]


def scored_days() -> list[date]:
    return [FIRST_DAY + timedelta(days=i) for i in range((LAST_DAY - FIRST_DAY).days + 1)]


def day_slice(tz: str, day: date) -> tuple[int, int]:
    """Indexes ``[i, j)`` of the hour axis whose labels are in ``(start, end]`` of the local day: the hours ending in it."""
    zone = ZoneInfo(tz)
    start = datetime.combine(day, datetime.min.time(), tzinfo=zone).astimezone(UTC)
    end = datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=zone).astimezone(UTC)
    origin = datetime.combine(request_first_day(), datetime.min.time(), tzinfo=UTC)
    first = int((start - origin).total_seconds() // 3600) + 1
    last = int((end - origin).total_seconds() // 3600) + 1
    return first, last


def fold(values: np.ndarray, how: str, complete: bool = False) -> float:
    """The maximum, minimum or sum of the hours of a day; ``nan`` when too many hours are missing.

    A sum needs every hour (a missing hour could hide the rain); a maximum or minimum needs ``MIN_DAY_COVERAGE`` of them.
    """
    if values.size == 0:
        return math.nan
    known = np.isfinite(values)
    needed = values.size if (complete or how == "sum") else math.ceil(MIN_DAY_COVERAGE * values.size)
    if int(known.sum()) < needed:
        return math.nan
    kept = values[known]
    if how == "max":
        return float(kept.max())
    if how == "min":
        return float(kept.min())
    return float(kept.sum())


def daily_from_hourly(hourly: Mapping[str, np.ndarray], tz: str, days: Sequence[date]) -> dict[str, np.ndarray]:
    """The daily quantities of a series of hours (forecast or observation), one value per day.

    ``hourly`` maps ``tmax``/``tmin`` (or ``t`` for both), ``rr``, ``ff`` and ``gust`` to arrays on the hour axis.
    """
    out = {q: np.full(len(days), np.nan) for q in DAILY}
    tmax = hourly.get("tmax", hourly.get("t"))
    tmin = hourly.get("tmin", hourly.get("t"))
    for k, day in enumerate(days):
        i, j = day_slice(tz, day)
        if tmax is not None:
            out["tx"][k] = fold(tmax[i:j], "max")
        if tmin is not None:
            out["tn"][k] = fold(tmin[i:j], "min")
        if hourly.get("rr") is not None:
            out["rr"][k] = fold(hourly["rr"][i:j], "sum")
        if hourly.get("ff") is not None:
            out["wmax"][k] = fold(hourly["ff"][i:j], "max")
        if hourly.get("gust") is not None:
            out["gust"][k] = fold(hourly["gust"][i:j], "max")
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Requests to Open-Meteo
# ---------------------------------------------------------------------------------------------------------------------


def chunks() -> list[tuple[date, date]]:
    """The requested days cut in four parts of about three months (a part is one request per point and kind)."""
    first, last = request_first_day(), request_last_day()
    total = (last - first).days + 1
    size = math.ceil(total / 4)
    out = []
    start = first
    while start <= last:
        end = min(last, start + timedelta(days=size - 1))
        out.append((start, end))
        start = end + timedelta(days=1)
    return out


def hourly_names(variables: Iterable[str], leads: Iterable[int] = LEADS) -> list[str]:
    return [f"{v}_previous_day{n}" for v in variables for n in leads]


def point_models(point: Point) -> tuple[str, ...]:
    return tuple(m for m in MODELS if m != "meteofrance_seamless" or point.in_mf_box)


def point_variables(point: Point) -> tuple[str, ...]:
    base = ("temperature_2m", "precipitation", "wind_speed_10m")
    return base + (("cloud_cover",) if point.source == "iem" else ())


def requests_for(point: Point) -> list[tuple[str, dict[str, str]]]:
    """The requests of a point: ``(label, params)``, the main one and, at a Meteo-France station, the gusts."""
    out = []
    for first, last in chunks():
        base = {
            "latitude": f"{point.lat:.4f}",
            "longitude": f"{point.lon:.4f}",
            "elevation": f"{point.alt:.0f}",
            "start_date": first.isoformat(),
            "end_date": last.isoformat(),
            "timezone": "GMT",
            "wind_speed_unit": "ms",
        }
        out.append(
            (
                f"{point.key}:main:{first.isoformat()}",
                {
                    **base,
                    "hourly": ",".join(hourly_names(point_variables(point))),
                    "models": ",".join(point_models(point)),
                },
            )
        )
        if point.source == "mf":
            out.append(
                (
                    f"{point.key}:gust:{first.isoformat()}",
                    {**base, "hourly": ",".join(hourly_names(("wind_gusts_10m",))), "models": ",".join(GUST_MODELS)},
                )
            )
    return out


def request_weight(params: Mapping[str, str]) -> float:
    """Weight of a request by dates, by the rule of ``app/collectors/weights.py`` (variables times models, days over 14)."""
    counted = dict(params)
    days = (date.fromisoformat(params["end_date"]) - date.fromisoformat(params["start_date"])).days + 1
    counted["forecast_days"], counted["past_days"] = str(days), "0"
    return open_meteo_weight(counted, default_forecast_days=7)


def canonical_url(params: Mapping[str, str]) -> str:
    return PREVIOUS_RUNS_URL + "?" + "&".join(f"{k}={params[k]}" for k in sorted(params))


def cache_key(params: Mapping[str, str]) -> str:
    return hashlib.sha256(canonical_url(params).encode("utf-8")).hexdigest()[:24]


class BudgetReached(RuntimeError):
    """The next request would pass a ceiling of weighted calls; ``wait_s`` says how long until it fits (inf: never today)."""

    def __init__(self, message: str, wait_s: float) -> None:
        super().__init__(message)
        self.wait_s = wait_s


@dataclass
class Ledger:
    """The weighted calls sent to Open-Meteo, booked before they leave, with rolling ceilings."""

    path: Path
    minute_cap: float = 500.0
    hour_cap: float = 4500.0
    day_cap: float = 9000.0
    _entries: list[tuple[float, float]] = field(default_factory=list, repr=False)

    def __post_init__(self) -> None:
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    self._entries.append((float(row["t"]), float(row["weight"])))

    def spent_since(self, seconds: float, now: Optional[float] = None) -> float:
        now = time.time() if now is None else now
        return sum(w for t, w in self._entries if t > now - seconds)

    def total(self) -> float:
        return sum(w for _, w in self._entries)

    def check(self, weight: float, now: Optional[float] = None) -> None:
        """Raise ``BudgetReached`` when ``weight`` more would pass a ceiling, with the wait until it would fit."""
        now = time.time() if now is None else now
        for window, cap, name in (
            (86400.0, self.day_cap, "day"),
            (3600.0, self.hour_cap, "hour"),
            (60.0, self.minute_cap, "minute"),
        ):
            if weight > cap:
                raise BudgetReached(f"a request of weight {weight} passes the {name} cap of {cap} by itself", math.inf)
            inside = sorted((t, w) for t, w in self._entries if t > now - window)
            spent = sum(w for _, w in inside)
            if spent + weight <= cap + 1e-9:
                continue
            # The oldest entries leave the window first: wait until enough of them have left.
            excess = spent + weight - cap
            freed, wait = 0.0, 0.0
            for t, w in inside:
                freed += w
                wait = t + window - now
                if freed >= excess - 1e-9:
                    break
            raise BudgetReached(f"{name} cap {cap}: {spent:.1f} spent in the last {name}", max(0.0, wait) + 1.0)

    def book(self, weight: float, label: str, now: Optional[float] = None) -> None:
        now = time.time() if now is None else now
        self._entries.append((now, weight))
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"t": round(now, 3), "weight": weight, "label": label}) + "\n")


def forecast_cache_path(cache: Path, params: Mapping[str, str]) -> Path:
    folder = cache / "open-meteo"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{cache_key(params)}.json.gz"


def parse_answer(
    payload: Mapping[str, Any], models: Sequence[str]
) -> dict[tuple[str, str, int], dict[datetime, float]]:
    """``(model, variable, lead) -> {UTC hour: value}`` of an answer of the Previous Runs API.

    With several models, Open-Meteo suffixes each name with ``_<model>``; with one, it does not. ``null`` is left out.
    """
    hourly = payload.get("hourly") or {}
    times = [datetime.fromisoformat(t).replace(tzinfo=UTC) for t in hourly.get("time", [])]
    out: dict[tuple[str, str, int], dict[datetime, float]] = {}
    for name, values in hourly.items():
        if name == "time" or "_previous_day" not in name:
            continue
        model = next((m for m in models if name.endswith("_" + m)), None)
        if model is None:
            if len(models) != 1:
                continue
            model, stem = models[0], name
        else:
            stem = name[: -(len(model) + 1)]
        variable, _, lead = stem.rpartition("_previous_day")
        series = {t: float(v) for t, v in zip(times, values, strict=False) if v is not None}
        out[(model, variable, int(lead))] = series
    return out


# Requests in a row without an answer (timeout, connection lost) before a run gives up.
MAX_UNANSWERED = 3


def fetch_forecasts(
    cache: Path, points: Sequence[Point], ledger: Ledger, client: httpx.Client, log: Any = print
) -> str:
    """Ask every missing request, in the order of the points; stop at a ceiling, an HTTP 429 or a network that is down.

    Returns why it stopped. A request that gets no answer is logged and left for the next run; its weight stays booked.
    """
    # France first, then the airports of France, Europe and the world; inside a group in an order that spreads the stations
    # over the country (a hash of the key), so that a partial fetch is already a sample of the whole group.
    ordered = sorted(points, key=lambda p: (GROUPS.index(p.group), zlib.crc32(p.key.encode("utf-8"))))
    todo = [(p, label, params) for p in ordered for label, params in requests_for(p)]
    missing = [(p, label, params) for p, label, params in todo if not forecast_cache_path(cache, params).exists()]
    log(f"{len(todo) - len(missing)} of {len(todo)} requests already in the cache; {len(missing)} to ask")
    unanswered = 0
    for _point, label, params in missing:
        weight = request_weight(params)
        while True:
            try:
                ledger.check(weight)
                break
            except BudgetReached as reached:
                if reached.wait_s > 3600 * 2:
                    log(f"stop: {reached} (the next request fits in about {reached.wait_s / 3600:.1f} h)")
                    return "budget"
                log(f"wait {reached.wait_s:.0f} s: {reached}")
                time.sleep(reached.wait_s)
        ledger.book(weight, label)
        try:
            response = client.get(PREVIOUS_RUNS_URL, params={k: params[k] for k in sorted(params)})
        except httpx.TransportError as error:
            unanswered += 1
            log(f"skip: no answer for {label}: {type(error).__name__}")
            if unanswered >= MAX_UNANSWERED:
                log(f"stop: {unanswered} requests in a row without an answer")
                return "network"
            continue
        unanswered = 0
        if response.status_code == 429:
            log(f"stop: HTTP 429 for {label}: {response.text[:200]}")
            return "429"
        if response.status_code != 200:
            log(f"skip: HTTP {response.status_code} for {label}: {response.text[:200]}")
            continue
        path = forecast_cache_path(cache, params)
        with gzip.open(path, "wt", encoding="utf-8") as handle:
            handle.write(response.text)
        log(f"ok {label} weight {weight} (24 h: {ledger.spent_since(86400):.0f}, total: {ledger.total():.0f})")
        time.sleep(1.0)
    return "done"


def load_forecasts(cache: Path, point: Point) -> dict[tuple[str, str, int], np.ndarray]:
    """``(model, variable, lead) -> array on the hour axis`` for a point, from the cache (``nan`` where not asked)."""
    axis = hour_axis()
    index = {t: i for i, t in enumerate(axis)}
    out: dict[tuple[str, str, int], np.ndarray] = {}
    for _label, params in requests_for(point):
        path = forecast_cache_path(cache, params)
        if not path.exists():
            continue
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            payload = json.load(handle)
        models = params["models"].split(",")
        for key, series in parse_answer(payload, models).items():
            array = out.setdefault(key, np.full(len(axis), np.nan))
            for t, v in series.items():
                i = index.get(t)
                if i is not None:
                    array[i] = v
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Observations
# ---------------------------------------------------------------------------------------------------------------------


def mf_hor_path(cache: Path, dept: str) -> Path:
    return cache / "mf_hor" / f"H_{dept}_latest-2025-2026.csv.gz"


def mf_value(row: Mapping[str, str], column: str) -> float:
    """A value of a Meteo-France hourly row, ``nan`` when empty or flagged doubtful (quality code 2)."""
    text = (row.get(column) or "").strip()
    if not text or (row.get("Q" + column) or "").strip() == "2":
        return math.nan
    return float(text)


MF_COLUMNS = {"t": "T", "tmax": "TX", "tmin": "TN", "rr": "RR1", "ff": "FF", "gust": "FXI"}


def read_mf_hourly(raw: bytes, wanted: Optional[set[str]] = None) -> dict[str, dict[str, Any]]:
    """``NUM_POSTE -> {"info": {...}, "<quantity>": array}`` on the hour axis, for the stations of a department file."""
    axis = hour_axis()
    origin = axis[0]
    out: dict[str, dict[str, Any]] = {}
    text = gzip.decompress(raw).decode("utf-8")
    for row in csv.DictReader(io.StringIO(text), delimiter=";"):
        key = row["NUM_POSTE"]
        if wanted is not None and key not in wanted:
            continue
        stamp = row["AAAAMMJJHH"]
        moment = datetime(int(stamp[:4]), int(stamp[4:6]), int(stamp[6:8]), int(stamp[8:10]), tzinfo=UTC)
        i = int((moment - origin).total_seconds() // 3600)
        if i < 0 or i >= len(axis):
            continue
        entry = out.get(key)
        if entry is None:
            entry = out[key] = {
                "info": {
                    "name": row["NOM_USUEL"],
                    "lat": float(row["LAT"]),
                    "lon": float(row["LON"]),
                    "alt": float(row["ALTI"] or 0),
                },
                **{q: np.full(len(axis), np.nan) for q in MF_COLUMNS},
            }
        for q, column in MF_COLUMNS.items():
            entry[q][i] = mf_value(row, column)
    return out


def select_france(cache: Path, log: Any = print) -> list[Point]:
    """Two stations per department, then the most complete mountain stations: a rule fixed before any score.

    A station is eligible when T, TX, TN and RR1 are known for 90 % of the hours of the scored year. In each department, the
    most complete one, and then the one farthest in altitude from it among the next most complete; then the
    ``EXTRA_MOUNTAIN_STATIONS`` most complete stations at 800 m or more not yet chosen.
    """
    days = scored_days()
    first, _ = day_slice("UTC", days[0])
    _, last = day_slice("UTC", days[-1])
    chosen: list[Point] = []
    mountain_pool: list[tuple[float, Point]] = []
    for path in sorted((cache / "mf_hor").glob("H_*_latest-2025-2026.csv.gz")):
        dept = path.name.split("_")[1]
        stations = read_mf_hourly(path.read_bytes())
        eligible: list[tuple[float, float, Point]] = []
        for key, entry in stations.items():
            share = min(float(np.isfinite(entry[q][first:last]).mean()) for q in ("t", "tmax", "tmin", "rr"))
            wind = float(np.isfinite(entry["ff"][first:last]).mean())
            if share < MIN_DAY_COVERAGE:
                continue
            info = entry["info"]
            point = Point(
                key=key,
                name=info["name"],
                group="FR",
                region=france_region(info["lat"], info["lon"], info["alt"]),
                lat=round(info["lat"], 4),
                lon=round(info["lon"], 4),
                alt=info["alt"],
                tz="Europe/Paris",
                source="mf",
                dept=dept,
            )
            if not point.in_mf_box:
                continue
            eligible.append((share + 0.01 * wind, info["alt"], point))
        eligible.sort(key=lambda e: (-e[0], e[2].key))
        if not eligible:
            log(f"department {dept}: no eligible station")
            continue
        picked = [eligible[0][2]]
        rest = eligible[1:8]
        if rest:
            picked.append(max(rest, key=lambda e: (abs(e[1] - eligible[0][1]), e[0]))[2])
        chosen.extend(picked[:STATIONS_PER_DEPARTMENT])
        mountain_pool.extend((e[0], e[2]) for e in eligible if e[1] >= MOUNTAIN_ALT_M and e[2] not in picked)
        log(f"department {dept}: {len(eligible)} eligible, chosen {[p.key for p in picked]}")
    mountain_pool.sort(key=lambda e: (-e[0], e[1].key))
    chosen.extend(p for _, p in mountain_pool[:EXTRA_MOUNTAIN_STATIONS])
    return chosen


def iem_params(ident: str) -> list[tuple[str, str]]:
    start = request_first_day() - timedelta(days=1)
    stop = request_last_day() + timedelta(days=2)
    params: list[tuple[str, str]] = [("station", ident)]
    params += [("data", d) for d in ("tmpf", "sknt", "skyc1", "skyc2", "skyc3", "skyc4", "p01i")]
    params += [
        ("sts", f"{start.isoformat()}T00:00:00Z"),
        ("ets", f"{stop.isoformat()}T00:00:00Z"),
        ("tz", "UTC"),
        ("format", "onlycomma"),
        ("latlon", "yes"),
        ("elev", "yes"),
        ("missing", "M"),
        ("trace", "0.0001"),
        ("report_type", "3"),
    ]
    return params


SKY_OKTAS = {
    "SKC": 0.0,
    "CLR": 0.0,
    "NSC": 0.0,
    "NCD": 0.0,
    "CAVOK": 0.0,
    "FEW": 1.5,
    "SCT": 3.5,
    "BKN": 6.0,
    "OVC": 8.0,
    "VV": 8.0,
}


def sky_oktas(layers: Sequence[str]) -> float:
    """The cloud cover of a METAR in oktas: the largest cover of its layers (``nan`` when no layer is reported)."""
    known = [SKY_OKTAS[c.strip()] for c in layers if c and c.strip() in SKY_OKTAS]
    return max(known) if known else math.nan


def read_iem(raw: bytes) -> tuple[dict[str, np.ndarray], dict[str, float]]:
    """Hourly arrays (``t``, ``ff``, ``cloud``, ``rr``) of the routine METAR of an airport, and its position.

    A routine report, made a few minutes before the hour, is given the nearest hour; its ``p01i`` is the rain of the hour that ends
    there (inches; a trace counts 0.0001 in). Two reports of the same hour (a correction): the last one wins.
    """
    axis = hour_axis()
    origin = axis[0]
    arrays = {q: np.full(len(axis), np.nan) for q in ("t", "ff", "cloud", "rr")}
    info: dict[str, float] = {}
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8"))):
        if not info:
            info = {"lat": float(row["lat"]), "lon": float(row["lon"]), "alt": float(row["elevation"])}
        valid = datetime.strptime(row["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
        i = int(round((valid - origin).total_seconds() / 3600.0))
        if i < 0 or i >= len(axis):
            continue
        if row.get("tmpf", "M") != "M":
            arrays["t"][i] = (float(row["tmpf"]) - 32.0) * 5.0 / 9.0
        if row.get("sknt", "M") != "M":
            arrays["ff"][i] = float(row["sknt"]) * KNOT_TO_MS
        cloud = sky_oktas([row.get(f"skyc{k}", "M") for k in range(1, 5)])
        if math.isfinite(cloud):
            arrays["cloud"][i] = cloud
        if row.get("p01i", "M") != "M":
            arrays["rr"][i] = float(row["p01i"]) * INCH_TO_MM
    return arrays, info


def iem_raw_path(cache: Path, ident: str) -> Path:
    return cache / "iem" / f"{ident}.csv"


def fetch_obs(cache: Path, client: httpx.Client, log: Any = print) -> list[Point]:
    """Download the METAR of every airport once (one second apart) and return the airports as points."""
    (cache / "iem").mkdir(parents=True, exist_ok=True)
    points = []
    for ident, name, group, region, tz in AIRPORTS:
        path = iem_raw_path(cache, ident)
        if not path.exists():
            time.sleep(1.2)
            response = client.get(IEM_URL, params=iem_params(ident), timeout=300.0)
            response.raise_for_status()
            path.write_bytes(response.content)
            log(f"IEM {ident}: {len(response.content)} bytes")
        arrays, info = read_iem(path.read_bytes())
        if not info or np.isfinite(arrays["t"]).mean() < 0.5:
            log(f"IEM {ident}: too few reports, left out")
            continue
        points.append(
            Point(ident, name, group, region, round(info["lat"], 4), round(info["lon"], 4), info["alt"], tz, "iem")
        )
    return points


# ---------------------------------------------------------------------------------------------------------------------
# The data set
# ---------------------------------------------------------------------------------------------------------------------

FORECAST_VARIABLE = {
    "t": "temperature_2m",
    "rr": "precipitation",
    "ff": "wind_speed_10m",
    "gust": "wind_gusts_10m",
    "cloud": "cloud_cover",
}


def vigie_model(point: Point, lead: int, quantity: str) -> str:
    """The model whose value Vigie serves for this point, lead and quantity (see the module docstring)."""
    if point.in_mf_box and lead <= MF_LEADS and quantity != "gust":
        return "meteofrance_seamless"
    return "best_match"


@dataclass
class Dataset:
    points: list[Point]
    days: list[date]
    # quantity -> array [competitor, point, day, lead]: daily values, or the mean absolute error of the hours for HOURLY
    forecast: dict[str, np.ndarray]
    observed: dict[str, np.ndarray]  # quantity -> [point, day]
    # hourly quantities: the signed error and the squared error averaged per day, for bias and RMSE
    hourly_bias: dict[str, np.ndarray]
    hourly_sq: dict[str, np.ndarray]


def build_dataset(cache: Path, points: Sequence[Point], log: Any = print) -> Dataset:
    days = scored_days()
    n_c, n_p, n_d, n_l = len(COMPETITORS), len(points), len(days), len(LEADS)
    forecast = {q: np.full((n_c, n_p, n_d, n_l), np.nan) for q in (*DAILY, *HOURLY)}
    observed = {q: np.full((n_p, n_d), np.nan) for q in DAILY}
    hourly_bias = {q: np.full((n_c, n_p, n_d, n_l), np.nan) for q in HOURLY}
    hourly_sq = {q: np.full((n_c, n_p, n_d, n_l), np.nan) for q in HOURLY}
    slices = {}
    mf_cache: dict[str, dict[str, dict[str, Any]]] = {}
    for p_i, point in enumerate(points):
        if point.source == "mf":
            if point.dept not in mf_cache:
                wanted = {p.key for p in points if p.source == "mf" and p.dept == point.dept}
                mf_cache = {point.dept: read_mf_hourly(mf_hor_path(cache, point.dept).read_bytes(), wanted)}
            obs_hourly = mf_cache[point.dept].get(point.key)
            if obs_hourly is None:
                log(f"{point.key}: not in its department file")
                continue
        else:
            obs_hourly, _ = read_iem(iem_raw_path(cache, point.key).read_bytes())
            if point.group != "WORLD" or not np.isfinite(obs_hourly["rr"]).any():
                obs_hourly = {**obs_hourly, "rr": None}
        obs_daily = daily_from_hourly(obs_hourly, point.tz, days)
        if point.source == "iem":
            obs_daily["gust"][:] = np.nan
        for q in DAILY:
            observed[q][p_i] = obs_daily[q]
        key = point.tz
        if key not in slices:
            slices[key] = [day_slice(point.tz, d) for d in days]
        raw = load_forecasts(cache, point)
        if not raw:
            continue
        for l_i, lead in enumerate(LEADS):
            per_model: dict[str, dict[str, np.ndarray]] = {}
            for model in MODELS:
                series = {q: raw.get((model, FORECAST_VARIABLE[q], lead)) for q in ("t", "rr", "ff", "gust", "cloud")}
                if all(v is None for v in series.values()):
                    continue
                per_model[model] = series
            values: dict[str, dict[str, Any]] = {}
            for model, series in per_model.items():
                values[model] = {
                    "hourly": series,
                    "daily": daily_from_hourly({k: v for k, v in series.items() if v is not None}, point.tz, days),
                }
            # Vigie: the model it serves, quantity by quantity.
            vigie_hourly = {}
            for q in ("t", "rr", "ff", "gust", "cloud"):
                model = vigie_model(point, lead, q)
                vigie_hourly[q] = per_model.get(model, {}).get(q)
            values[VIGIE] = {
                "hourly": vigie_hourly,
                "daily": daily_from_hourly({k: v for k, v in vigie_hourly.items() if v is not None}, point.tz, days),
            }
            for c_i, competitor in enumerate(COMPETITORS):
                if competitor not in values:
                    continue
                for q in DAILY:
                    forecast[q][c_i, p_i, :, l_i] = values[competitor]["daily"][q]
                for q in HOURLY:
                    f = values[competitor]["hourly"].get(q)
                    o = obs_hourly.get(q) if obs_hourly.get(q) is not None else None
                    if f is None or o is None:
                        continue
                    f = f * (8.0 / 100.0) if q == "cloud" else f
                    err = f - o
                    for d_i, (i, j) in enumerate(slices[key]):
                        e = err[i:j]
                        known = np.isfinite(e)
                        if known.sum() < math.ceil(MIN_DAY_COVERAGE * e.size):
                            continue
                        forecast[q][c_i, p_i, d_i, l_i] = float(np.abs(e[known]).mean())
                        hourly_bias[q][c_i, p_i, d_i, l_i] = float(e[known].mean())
                        hourly_sq[q][c_i, p_i, d_i, l_i] = float((e[known] ** 2).mean())
        if p_i % 25 == 0:
            log(f"built {p_i + 1} of {n_p} points")
    data = Dataset(list(points), days, forecast, observed, hourly_bias, hourly_sq)
    add_mean(data)
    add_corrections(data)
    return data


def add_mean(data: Dataset) -> None:
    """The plain mean of the named models (``best_match`` left out, as it is itself a blend), when at least four answer."""
    named = [COMPETITORS.index(m) for m in MODELS if m != "best_match"]
    c_mean = COMPETITORS.index(MEAN)
    for q in DAILY:
        stack = data.forecast[q][named]
        count = np.isfinite(stack).sum(axis=0)
        total = np.where(np.isfinite(stack), stack, 0.0).sum(axis=0)
        mean = total / np.maximum(count, 1)
        data.forecast[q][c_mean] = np.where(count >= MIN_MODELS_FOR_MEAN, mean, np.nan)


def station_fold(key: str) -> int:
    return zlib.crc32(key.encode("utf-8")) % CV_STATION_FOLDS


def cross_validated(
    features: np.ndarray, target: np.ndarray, station_folds: np.ndarray, half: np.ndarray, ridge: float = 1e-3
) -> np.ndarray:
    """Out-of-sample predictions of ``target ~ a + features @ b``, fitted by least squares.

    A row is predicted by a fit on the rows of the OTHER stations (5 groups by a hash of the key) AND of the OTHER half of the
    year: neither the station nor the season of a predicted row was seen by its fit. Rows with a missing value are left out of
    the fits and predicted ``nan``.
    """
    out = np.full(target.shape, np.nan)
    usable = np.isfinite(target) & np.all(np.isfinite(features), axis=1)
    predictable = np.all(np.isfinite(features), axis=1)
    design = np.column_stack([np.ones(len(features)), np.nan_to_num(features)])
    for fold in range(CV_STATION_FOLDS):
        for h in (0, 1):
            train = usable & (station_folds != fold) & (half != h)
            test = predictable & (station_folds == fold) & (half == h)
            if train.sum() < design.shape[1] * 10 or not test.any():
                continue
            x, y = design[train], target[train]
            gram = x.T @ x + ridge * np.eye(x.shape[1])
            coef = np.linalg.solve(gram, x.T @ y)
            out[test] = design[test] @ coef
    return out


def add_corrections(data: Dataset) -> None:
    """``vigie_linear``: Vigie corrected by a straight line; ``models_linear``: a linear blend of the named models (missing
    models filled with the mean of the others). Both cross-validated (``cross_validated``), fitted per daily quantity, lead and
    kind of station (Meteo-France or airport). Precipitation is clipped at 0."""
    folds = np.array([station_fold(p.key) for p in data.points])
    n_d = len(data.days)
    half_of_day = (np.arange(n_d) >= n_d // 2).astype(int)
    kinds = np.array([p.source for p in data.points])
    c_v, c_vl, c_ml = COMPETITORS.index(VIGIE), COMPETITORS.index(VIGIE_LINEAR), COMPETITORS.index(MODELS_LINEAR)
    named = [COMPETITORS.index(m) for m in MODELS if m != "best_match"]
    for q in DAILY:
        for l_i in range(len(LEADS)):
            for kind in ("mf", "iem"):
                sel = np.where(kinds == kind)[0]
                if sel.size == 0:
                    continue
                obs = data.observed[q][sel].reshape(-1)
                st = np.repeat(folds[sel], n_d)
                hf = np.tile(half_of_day, sel.size)
                vig = data.forecast[q][c_v, sel, :, l_i].reshape(-1)
                pred = cross_validated(vig[:, None], obs, st, hf)
                stack = np.stack([data.forecast[q][c, sel, :, l_i].reshape(-1) for c in named], axis=1)
                n_known = np.isfinite(stack).sum(axis=1)
                row_mean = np.where(np.isfinite(stack), stack, 0.0).sum(axis=1) / np.maximum(n_known, 1)
                enough = n_known >= MIN_MODELS_FOR_MEAN
                filled = np.where(np.isfinite(stack), stack, row_mean[:, None])
                filled[~enough] = np.nan
                pred_m = cross_validated(filled, obs, st, hf)
                if q == "rr":
                    pred, pred_m = np.clip(pred, 0, None), np.clip(pred_m, 0, None)
                data.forecast[q][c_vl, sel, :, l_i] = pred.reshape(sel.size, n_d)
                data.forecast[q][c_ml, sel, :, l_i] = pred_m.reshape(sel.size, n_d)


# ---------------------------------------------------------------------------------------------------------------------
# Scores
# ---------------------------------------------------------------------------------------------------------------------


def block_resamples(
    n_days: int, n_boot: int = BOOTSTRAP_RESAMPLES, block: int = BOOTSTRAP_BLOCK_DAYS, seed: int = BOOTSTRAP_SEED
) -> list[np.ndarray]:
    """Resamples of the days by blocks of consecutive days (the weather of a week hangs together), all points of a day together."""
    rng = np.random.default_rng(seed)
    starts = np.arange(0, n_days, block)
    out = []
    for _ in range(n_boot):
        picked = rng.choice(starts, size=len(starts), replace=True)
        out.append(np.concatenate([np.arange(s, min(s + block, n_days)) for s in picked]))
    return out


def scores_of(f: np.ndarray, o: np.ndarray) -> dict[str, float]:
    """MAE, bias and RMSE of forecasts ``f`` against observations ``o`` (paired, finite values only)."""
    ok = np.isfinite(f) & np.isfinite(o)
    n = int(ok.sum())
    if n == 0:
        return {"n": 0}
    e = f[ok] - o[ok]
    return {"n": n, "mae": float(np.abs(e).mean()), "bias": float(e.mean()), "rmse": float(np.sqrt((e**2).mean()))}


def rain_scores(f: np.ndarray, o: np.ndarray, event: float = RAIN_EVENT_MM) -> dict[str, float]:
    """Detection of the days of ``event`` mm or more: POD, FAR, CSI, frequency bias and the Brier score of a 0/1 forecast."""
    ok = np.isfinite(f) & np.isfinite(o)
    fe, oe = f[ok] >= event, o[ok] >= event
    hits = int((fe & oe).sum())
    misses = int((~fe & oe).sum())
    false = int((fe & ~oe).sum())
    n = int(ok.sum())
    out: dict[str, float] = {"n": n, "hits": hits, "misses": misses, "false_alarms": false}
    out["pod"] = hits / (hits + misses) if hits + misses else math.nan
    out["far"] = false / (hits + false) if hits + false else math.nan
    out["csi"] = hits / (hits + misses + false) if hits + misses + false else math.nan
    out["frequency_bias"] = (hits + false) / (hits + misses) if hits + misses else math.nan
    out["brier"] = float(((fe.astype(float) - oe.astype(float)) ** 2).mean()) if n else math.nan
    return out


def brier(prob: np.ndarray, o: np.ndarray, event: float = RAIN_EVENT_MM) -> dict[str, float]:
    ok = np.isfinite(prob) & np.isfinite(o)
    n = int(ok.sum())
    if not n:
        return {"n": 0}
    oe = (o[ok] >= event).astype(float)
    clim = oe.mean()
    b = float(((prob[ok] - oe) ** 2).mean())
    ref = float(((clim - oe) ** 2).mean())
    return {"n": n, "brier": b, "brier_skill_vs_frequency": 1.0 - b / ref if ref else math.nan}


def paired_difference(err_a: np.ndarray, err_b: np.ndarray, resamples: Sequence[np.ndarray]) -> dict[str, float]:
    """MAE of ``a`` minus MAE of ``b`` on their common pairs, with its 95 % interval by block bootstrap over days.

    ``err_a`` and ``err_b`` are absolute errors ``[point, day]``.
    """
    common = np.isfinite(err_a) & np.isfinite(err_b)
    a = np.where(common, err_a, 0.0).sum(axis=0)
    b = np.where(common, err_b, 0.0).sum(axis=0)
    n = common.sum(axis=0).astype(float)
    if n.sum() == 0:
        return {"n": 0}
    diff = float((a.sum() - b.sum()) / n.sum())
    boots = []
    for idx in resamples:
        nn = n[idx].sum()
        if nn:
            boots.append((a[idx].sum() - b[idx].sum()) / nn)
    low, high = (float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))) if boots else (math.nan, math.nan)
    return {
        "n": int(n.sum()),
        "diff": diff,
        "low": low,
        "high": high,
        "mae_a": float(a.sum() / n.sum()),
        "mae_b": float(b.sum() / n.sum()),
    }


def absolute_errors(data: Dataset, q: str, c_i: int, sel: np.ndarray, l_i: int) -> np.ndarray:
    if q in HOURLY:
        return data.forecast[q][c_i, sel, :, l_i]
    return np.abs(data.forecast[q][c_i, sel, :, l_i] - data.observed[q][sel])


def score(data: Dataset, log: Any = print) -> dict[str, Any]:
    """Every table of the report, as plain numbers."""
    resamples = block_resamples(len(data.days))
    groups = {g: np.array([i for i, p in enumerate(data.points) if p.group == g]) for g in GROUPS}
    regions: dict[str, np.ndarray] = {}
    for i, p in enumerate(data.points):
        regions.setdefault(f"{p.group}/{p.region}", []).append(i)  # type: ignore[arg-type]
    regions = {k: np.array(v) for k, v in regions.items()}
    out: dict[str, Any] = {"tables": [], "differences": [], "rain": [], "brier": [], "per_point": []}
    c_v = COMPETITORS.index(VIGIE)
    for scope_name, scope in [*groups.items(), *regions.items()]:
        if scope.size == 0:
            continue
        for q in (*DAILY, *HOURLY):
            for l_i, lead in enumerate(LEADS):
                for c_i, competitor in enumerate(COMPETITORS):
                    if q in HOURLY:
                        mae = data.forecast[q][c_i, scope, :, l_i]
                        ok = np.isfinite(mae)
                        if not ok.any():
                            continue
                        row = {
                            "n": int(ok.sum()),
                            "mae": float(mae[ok].mean()),
                            "bias": float(data.hourly_bias[q][c_i, scope, :, l_i][ok].mean()),
                            "rmse": float(np.sqrt(data.hourly_sq[q][c_i, scope, :, l_i][ok].mean())),
                        }
                    else:
                        row = scores_of(data.forecast[q][c_i, scope, :, l_i], data.observed[q][scope])
                        if not row["n"]:
                            continue
                    out["tables"].append(
                        {"scope": scope_name, "quantity": q, "lead": lead, "competitor": competitor, **row}
                    )
                    if q == "rr":
                        rs = rain_scores(data.forecast[q][c_i, scope, :, l_i], data.observed[q][scope])
                        out["rain"].append({"scope": scope_name, "lead": lead, "competitor": competitor, **rs})
                if scope_name not in GROUPS:
                    continue
                err_v = absolute_errors(data, q, c_v, scope, l_i)
                for c_i, competitor in enumerate(COMPETITORS):
                    if c_i == c_v:
                        continue
                    d = paired_difference(err_v, absolute_errors(data, q, c_i, scope, l_i), resamples)
                    if d["n"]:
                        out["differences"].append(
                            {"scope": scope_name, "quantity": q, "lead": lead, "versus": competitor, **d}
                        )
            if q == "rr":
                named = [COMPETITORS.index(m) for m in MODELS if m != "best_match"]
                for l_i, lead in enumerate(LEADS):
                    stack = data.forecast["rr"][named][..., l_i][:, scope]  # [model, point, day]
                    count = np.isfinite(stack).sum(axis=0)
                    prob = np.where(
                        count >= MIN_MODELS_FOR_MEAN,
                        (stack >= RAIN_EVENT_MM).sum(axis=0) / np.maximum(count, 1),
                        np.nan,
                    )
                    out["brier"].append(
                        {
                            "scope": scope_name,
                            "lead": lead,
                            "competitor": "share_of_models",
                            **brier(prob, data.observed["rr"][scope]),
                        }
                    )
                    for c_i, competitor in enumerate(COMPETITORS):
                        f = data.forecast["rr"][c_i, scope, :, l_i]
                        p01 = np.where(np.isfinite(f), (f >= RAIN_EVENT_MM).astype(float), np.nan)
                        out["brier"].append(
                            {
                                "scope": scope_name,
                                "lead": lead,
                                "competitor": competitor,
                                **brier(p01, data.observed["rr"][scope]),
                            }
                        )
    for p_i, point in enumerate(data.points):
        row: dict[str, Any] = {
            "key": point.key,
            "name": point.name,
            "group": point.group,
            "region": point.region,
            "lat": point.lat,
            "lon": point.lon,
            "alt": point.alt,
            "dept": point.dept,
        }
        for q in (*DAILY, *HOURLY):
            for l_i, lead in enumerate(LEADS):
                for c_i, competitor in enumerate(COMPETITORS):
                    err = absolute_errors(data, q, c_i, np.array([p_i]), l_i)
                    ok = np.isfinite(err)
                    if ok.sum() >= 30:
                        row[f"{q}:{lead}:{competitor}"] = round(float(err[ok].mean()), 4)
        out["per_point"].append(row)
    log(f"scored {len(out['tables'])} table rows and {len(out['differences'])} differences")
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------------------------------------------------


def make_client() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT}, timeout=httpx.Timeout(300.0, connect=30.0), follow_redirects=True
    )


def stamp_log(path: Path):
    def log(message: str) -> None:
        line = f"{datetime.now(UTC).isoformat(timespec='seconds')} {message}"
        print(line, flush=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    return log


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=("select-france", "fetch-obs", "plan", "fetch-forecasts", "score"))
    parser.add_argument("--cache", type=Path, required=True, help="the folder of the downloads, outside the repository")
    parser.add_argument("--minute-cap", type=float, default=500.0)
    parser.add_argument("--hour-cap", type=float, default=4500.0)
    parser.add_argument("--day-cap", type=float, default=9000.0)
    parser.add_argument("--out", type=Path, help="score: the results file (.json.gz)")
    parser.add_argument(
        "--only", help="fetch-forecasts and score: only these point keys (comma-separated), for a trial"
    )
    args = parser.parse_args(argv)
    cache: Path = args.cache
    cache.mkdir(parents=True, exist_ok=True)
    log = stamp_log(cache / "bench.log")
    points = load_points(cache)
    if args.only and args.command in ("fetch-forecasts", "score"):
        keep = set(args.only.split(","))
        points = [p for p in points if p.key in keep]
    if args.command == "select-france":
        france = select_france(cache, log)
        save_points(cache, [*france, *(p for p in points if p.source != "mf")])
        log(f"{len(france)} Meteo-France stations chosen")
        return 0
    if args.command == "fetch-obs":
        with make_client() as client:
            airports = fetch_obs(cache, client, log)
        save_points(cache, [*(p for p in points if p.source == "mf"), *airports])
        log(f"{len(airports)} airports kept")
        return 0
    if args.command == "plan":
        total = missing = 0.0
        for point in points:
            for _, params in requests_for(point):
                w = request_weight(params)
                total += w
                if not forecast_cache_path(cache, params).exists():
                    missing += w
        ledger = Ledger(cache / "open-meteo-ledger.jsonl")
        log(
            f"{len(points)} points; weight of all requests {total:.0f}, still to ask {missing:.0f}; spent so far {ledger.total():.0f}"
        )
        return 0
    if args.command == "fetch-forecasts":
        ledger = Ledger(cache / "open-meteo-ledger.jsonl", args.minute_cap, args.hour_cap, args.day_cap)
        with make_client() as client:
            why = fetch_forecasts(cache, points, ledger, client, log)
        return {"done": 0, "budget": 0, "429": 3, "network": 4}[why]
    if args.command == "score":
        data = build_dataset(cache, points, log)
        results = score(data, log)
        results["meta"] = {
            "first_day": FIRST_DAY.isoformat(),
            "last_day": LAST_DAY.isoformat(),
            "leads": list(LEADS),
            "competitors": list(COMPETITORS),
            "points": [asdict(p) for p in points],
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        out = args.out or (cache / "results.json.gz")
        with gzip.open(out, "wt", encoding="utf-8") as handle:
            json.dump(results, handle, separators=(",", ":"), allow_nan=True)
        log(f"results written to {out}")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
