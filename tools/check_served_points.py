"""Check what the running instance serves: blocks that are empty although their source is healthy, and data that stopped moving.

``tools/check_live_feeds.py`` asks the providers whether their format still parses. This tool asks **our own instance**
(``https://vigie.auxfilsdesidees.fr`` by default) what a visitor gets, the way the audit of 2026-12-18 did by hand:

- ``/v1/point`` of 12 witness places (``compact=false``, the web profile), one block at a time;
- ``/v1/radar/{area}`` of every radar area;
- ``/v1/health``: which sources are healthy, and the clocks of the scheduler, the town summary and the archives.

Each check of each place gets one outcome:

- ``ok``: there is data.
- ``n/a``: absent by design (the place is outside the area of the source: AROME, the France box, the overseas boxes, CAMS
  Europe, VigiEau's territories). Never counted.
- ``source down``: empty, but ``/v1/health`` says a source of the block is not healthy. The alerts of the server (``vmalert``)
  watch that; this tool only reports it.
- ``EMPTY``: empty, ``null`` or ``unavailable`` although every source of the block is healthy and covers the place.
- ``FROZEN``: there is data, but its time is too old (the radar of France served the images of 2026-12-14 for four days while
  every health check said ``ok``).
- ``known``: an ``EMPTY`` or ``FROZEN`` already listed in ``KNOWN`` (with where it was found). It does not fail the run, so
  that a red run always means something new. A known defect that is no longer seen is reported as ``gone``: remove it from
  ``KNOWN``.

The exit code is 1 when there is at least one ``EMPTY`` or ``FROZEN`` that is not known, else 0. An instance that does not
answer is reported (``unreachable``) but fails only with ``--strict``: being down is what Gatus and ``vmalert`` watch.

It is deterministic and asks nothing but our own instance: 19 requests, the ``/v1/point`` ones spaced by 7 seconds (the
public limit is 10 a minute and 120 an hour for one address). The daily workflow ``.github/workflows/live-feeds.yml`` runs
it and writes the matrix in the summary of the run; so can you::

    python tools/check_served_points.py
    python tools/check_served_points.py --base-url http://127.0.0.1:8082 --spacing 0
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from app.collectors.flood_air import is_in_cams_europe  # noqa: E402
from app.collectors.meteofrance_lightning import in_arome_domain  # noqa: E402
from app.collectors.meteofrance_overseas import in_overseas_box  # noqa: E402
from app.collectors.meteofrance_radar import AREAS as RADAR_AREAS  # noqa: E402
from app.collectors.meteofrance_weather import in_france_box  # noqa: E402

DEFAULT_BASE_URL = "https://vigie.auxfilsdesidees.fr"
DEFAULT_SPACING_S = 7.0
TIMEOUT_S = 60.0

# VigiEau's territories (``docs/data-sources.md``: France, Guadeloupe, Martinique, French Guiana, Réunion, Mayotte).
VIGIEAU_COUNTRIES = frozenset({"FR", "GP", "MQ", "GF", "RE", "YT"})

# How old a time may be before the data is called frozen. Each one is several times the normal rhythm of its source.
RADAR_MAX_AGE_S = 30 * 60  # images every 5 minutes; /v1/radar itself says `unavailable` past 30 minutes
NOWCAST_MAX_AGE_S = 60 * 60  # the 15-minute rain starts at the current quarter of an hour
HOURLY_MAX_AGE_S = 3 * 3600  # the first hour of `hourly` is the current one
# The 72 hours are read with the series of the cell, kept 6 hours, and served from the current hour: 66 to 72 of them is normal
# (71 seen on 2026-12-20 in France). Fewer than 60 is a series that stops short (AROME-OM: about 37).
HOURLY_MIN_HOURS = 60
SHORT_TERM_MAX_AGE_S = 6 * 3600  # AROME-PI: a run every hour
STORMS_MAX_AGE_S = 12 * 3600  # AROME lightning: a run every 3 hours
TOWNS_MAX_AGE_S = 2 * 3600  # the town summary is read twice an hour (H+07, H+47)
SCHEDULER_MAX_AGE_S = 10 * 60  # a cycle every 90 seconds
VIGILANCE_ARCHIVE_MAX_AGE_S = 3 * 3600  # 2,000 to 4,000 new warnings a day
SURF_ARCHIVE_MAX_AGE_S = 26 * 3600  # MFWAM: a run every 12 hours


@dataclass(frozen=True)
class Place:
    key: str
    name: str
    lat: float
    lon: float
    country: str
    # Blocks expected here although no box of the code says so: the avalanche bulletin of a massif, in winter only.
    avalanche_season: bool = False


# The witnesses of the audit of 2026-12-18 (``contexte`` of the repository owner), in the same order.
PLACES: tuple[Place, ...] = (
    Place("paris", "Paris", 48.85, 2.35, "FR"),
    Place("chamonix", "Chamonix", 45.92, 6.87, "FR", avalanche_season=True),
    Place("marseille", "Marseille", 43.30, 5.37, "FR"),
    Place("brest", "Brest", 48.39, -4.49, "FR"),
    Place("ajaccio", "Ajaccio", 41.92, 8.74, "FR"),
    Place("fort-de-france", "Fort-de-France", 14.60, -61.07, "MQ"),
    Place("london", "London", 51.51, -0.13, "GB"),
    Place("oslo", "Oslo", 59.91, 10.75, "NO"),
    Place("rome", "Rome", 41.90, 12.50, "IT"),
    Place("tokyo", "Tokyo", 35.68, 139.75, "JP"),
    Place("sydney", "Sydney", -33.87, 151.21, "AU"),
    Place("reykjavik", "Reykjavik", 64.15, -21.94, "IS"),
)

# Defects already seen, by (check, place); "*" for every place. Each says where it was found. They are reported as `known` and
# do not fail the run; remove a line when the run reports it `gone`.
KNOWN: dict[tuple[str, str], str] = {
    ("hourly.hours", "fort-de-france"): "audit 2026-12-18 §2.1: AROME-OM stops at about +38 h",
    ("hourly.fields", "fort-de-france"): "audit 2026-12-18 §2.1: AROME-OM lacks feels-like, dew point, cloud layers",
    ("current.feels_like", "fort-de-france"): "audit 2026-12-18 §2.1: AROME-OM has no feels-like",
    ("daily.wind", "fort-de-france"): "2026-12-20: the days past AROME-OM took no wind from Open-Meteo's hours, fixed by fix/overseas-day-winds, gone once deployed",
    ("daily.rain_probability_late", "*"): "audit 2026-12-18 §2.3: days past the horizon of ECMWF",
    ("flood_risk", "reykjavik"): "audit 2026-12-18 §2.4: GloFAS has no discharge on this coastal cell",
    ("drought", "fort-de-france"): "state of 2026-12-18: VigiEau, groundwater of Martinique",
}


@dataclass
class Outcome:
    check: str
    place: str
    status: str  # ok, n/a, source down, EMPTY, FROZEN, known, unreachable
    detail: str = ""


@dataclass
class Report:
    outcomes: list[Outcome] = field(default_factory=list)
    gone: list[tuple[tuple[str, str], str]] = field(default_factory=list)

    def add(self, check: str, place: str, status: str, detail: str = "") -> None:
        if status in ("EMPTY", "FROZEN"):
            note = KNOWN.get((check, place)) or KNOWN.get((check, "*"))
            if note is not None:
                status, detail = "known", f"{detail} ({note})"
        self.outcomes.append(Outcome(check, place, status, detail))

    def failures(self) -> list[Outcome]:
        return [o for o in self.outcomes if o.status in ("EMPTY", "FROZEN")]

    def unreachable(self) -> list[Outcome]:
        return [o for o in self.outcomes if o.status == "unreachable"]

    def find_gone(self, places: Iterable[str]) -> None:
        """A known defect is gone when its check ran on its place (or on every place for "*") and none of them is still known."""
        places = list(places)
        for key, note in KNOWN.items():
            check, place = key
            targets = places if place == "*" else [place]
            ran = [o for o in self.outcomes if o.check == check and o.place in targets]
            if ran and all(o.status in ("ok", "n/a") for o in ran):
                self.gone.append((key, note))


# ---------------------------------------------------------------------------------------------------------------------
# Checks of one /v1/point answer. Each returns (status, detail); the sources are those of `/v1/health` behind the block.


Check = Callable[[Place, dict[str, Any], float], tuple[str, str]]


def _weather_sources(place: Place) -> tuple[str, ...]:
    if in_france_box(place.lat, place.lon):
        return ("meteofrance_weather", "open_meteo_hd")
    if in_overseas_box(place.lat, place.lon):
        return ("meteofrance_overseas", "open_meteo_hd")
    return ("open_meteo_hd",)


def _age(now: float, epoch: Any) -> Optional[float]:
    return None if not isinstance(epoch, (int, float)) else now - float(epoch)


def _all_null(rows: list[dict[str, Any]], key: str) -> bool:
    return all(r.get(key) is None for r in rows)


def check_current(place: Place, point: dict[str, Any], now: float) -> tuple[str, str]:
    current = point.get("current")
    if not isinstance(current, dict):
        return "EMPTY", "no `current`"
    missing = [k for k in ("temp_c", "wind_kmh", "humidity_pct", "pressure_hpa") if current.get(k) is None]
    return ("EMPTY", "null: " + ", ".join(missing)) if missing else ("ok", "")


def check_current_feels_like(place: Place, point: dict[str, Any], now: float) -> tuple[str, str]:
    current = point.get("current") or {}
    return ("EMPTY", "`current.feels_like_c` null") if current.get("feels_like_c") is None else ("ok", "")


def check_daily(place: Place, point: dict[str, Any], now: float) -> tuple[str, str]:
    daily = point.get("daily") or []
    if len(daily) < 14:
        return "EMPTY", f"{len(daily)} days instead of 14"
    raw_offset = point.get("utc_offset_s")
    offset = raw_offset if isinstance(raw_offset, int) else 0
    today = (datetime.fromtimestamp(now, timezone.utc) + timedelta(seconds=offset)).date()
    first = str(daily[0].get("date") or "")
    if first < (today - timedelta(days=1)).isoformat():
        return "FROZEN", f"first day {first}, today {today.isoformat()}"
    missing = [k for k in ("tmin", "tmax", "rain_mm", "wind_max", "code") if _all_null(daily, k)]
    return ("EMPTY", "null on every day: " + ", ".join(missing)) if missing else ("ok", "")


def check_daily_wind(place: Place, point: dict[str, Any], now: float) -> tuple[str, str]:
    daily = point.get("daily") or []
    missing = [k for k in ("wind_deg", "gust_max") if daily and _all_null(daily, k)]
    return ("EMPTY", "null on every day: " + ", ".join(missing)) if missing else ("ok", "")


def check_daily_rain_probability(first: int, last: int) -> Check:
    def check(place: Place, point: dict[str, Any], now: float) -> tuple[str, str]:
        days = (point.get("daily") or [])[first - 1 : last]
        empty = [d.get("date") for d in days if d.get("rain_probability_pct") is None]
        return ("EMPTY", f"no rain probability on {len(empty)} of days {first}-{last}") if empty else ("ok", "")

    return check


HOURLY_FIELDS = (
    "temp_c",
    "feels_like_c",
    "dew_point_c",
    "precipitation_mm",
    "precipitation_probability_pct",
    "wind_kmh",
    "wind_gust_kmh",
    "cloud_cover_pct",
    "cloud_low_pct",
    "cloud_mid_pct",
    "cloud_high_pct",
    "pressure_hpa",
    "uv_index",
    "shortwave_wm2",
    "is_day",
)  # not `freezing_level_m`: the site does not show it, and models without it are normal (audit 2026-12-18 §4)


def check_hourly_hours(place: Place, point: dict[str, Any], now: float) -> tuple[str, str]:
    hourly = point.get("hourly") or []
    if not hourly:
        return "EMPTY", "no `hourly`"
    age = _age(now, hourly[0].get("time_utc"))
    if age is None or age > HOURLY_MAX_AGE_S:
        return "FROZEN", f"first hour {age and round(age / 3600, 1)} h old"
    if len(hourly) < HOURLY_MIN_HOURS:
        return "EMPTY", f"{len(hourly)} hours, fewer than {HOURLY_MIN_HOURS} (72 asked)"
    return "ok", ""


def check_hourly_fields(place: Place, point: dict[str, Any], now: float) -> tuple[str, str]:
    hourly = point.get("hourly") or []
    missing = [k for k in HOURLY_FIELDS if hourly and _all_null(hourly, k)]
    return ("EMPTY", "null on every hour: " + ", ".join(missing)) if missing else ("ok", "")


def check_list(key: str) -> Check:
    def check(place: Place, point: dict[str, Any], now: float) -> tuple[str, str]:
        return ("EMPTY", f"`{key}` empty") if not point.get(key) else ("ok", "")

    return check


def check_rain_nowcast(place: Place, point: dict[str, Any], now: float) -> tuple[str, str]:
    nowcast = point.get("rain_nowcast")
    if not isinstance(nowcast, dict) or not nowcast.get("mm_per_step"):
        return "EMPTY", "no rain of the next hour"
    age = _age(now, nowcast.get("start_utc"))
    if age is None or age > NOWCAST_MAX_AGE_S:
        return "FROZEN", f"rain of the next hour starts {age and round(age / 60)} min ago"
    return "ok", ""


def check_radar_at_point(place: Place, point: dict[str, Any], now: float) -> tuple[str, str]:
    nowcast = point.get("rain_nowcast") or {}
    age = _age(now, nowcast.get("radar_timestamp_utc"))
    if age is None:
        return "EMPTY", "no radar image"
    return ("FROZEN", f"radar image {round(age / 60)} min old") if age > RADAR_MAX_AGE_S else ("ok", "")


def check_run(key: str, max_age_s: float) -> Check:
    def check(place: Place, point: dict[str, Any], now: float) -> tuple[str, str]:
        block = point.get(key)
        if not isinstance(block, dict):
            return "EMPTY", f"no `{key}`"
        age = _age(now, block.get("run_utc"))
        if age is not None and age > max_age_s:
            return "FROZEN", f"run {round(age / 3600, 1)} h old"
        return "ok", ""

    return check


def check_block(key: str) -> Check:
    def check(place: Place, point: dict[str, Any], now: float) -> tuple[str, str]:
        return ("EMPTY", f"no `{key}`") if not isinstance(point.get(key), dict) else ("ok", "")

    return check


def check_air(place: Place, point: dict[str, Any], now: float) -> tuple[str, str]:
    air = point.get("air_quality")
    if not isinstance(air, dict) or air.get("european_aqi") is None and air.get("pm2_5_ugm3") is None:
        return "EMPTY", "no air quality"
    return "ok", ""


def check_pollens(place: Place, point: dict[str, Any], now: float) -> tuple[str, str]:
    air = point.get("air_quality") or {}
    return ("EMPTY", "no pollens") if not air.get("pollens") else ("ok", "")


def check_space_weather(place: Place, point: dict[str, Any], now: float) -> tuple[str, str]:
    space = point.get("space_weather")
    return ("EMPTY", "no Kp") if not isinstance(space, dict) or space.get("solar_kp") is None else ("ok", "")


def check_drought(place: Place, point: dict[str, Any], now: float) -> tuple[str, str]:
    drought = point.get("drought")
    if not isinstance(drought, dict):
        return "EMPTY", "no `drought`"
    return ("EMPTY", "status `unavailable`") if drought.get("status") == "unavailable" else ("ok", "")


def check_avalanche(place: Place, point: dict[str, Any], now: float) -> tuple[str, str]:
    avalanche = point.get("avalanche")
    return ("EMPTY", "no avalanche bulletin") if not isinstance(avalanche, dict) else ("ok", "")


def in_avalanche_season(now: float) -> bool:
    """Météo-France publishes its bulletins (BRA) from about mid-December to the end of April; outside, none is expected."""
    day = datetime.fromtimestamp(now, timezone.utc)
    return day.month in (1, 2, 3, 4) or (day.month == 12 and day.day >= 20)


@dataclass(frozen=True)
class PointCheck:
    name: str
    sources: Callable[[Place], tuple[str, ...]]
    applies: Callable[[Place, float], bool]
    run: Check


def _always(place: Place, now: float) -> bool:
    return True


def _france(place: Place, now: float) -> bool:
    return in_france_box(place.lat, place.lon)


def _fixed(*ids: str) -> Callable[[Place], tuple[str, ...]]:
    return lambda place: ids


POINT_CHECKS: tuple[PointCheck, ...] = (
    PointCheck("current", _weather_sources, _always, check_current),
    PointCheck("current.feels_like", _weather_sources, _always, check_current_feels_like),
    PointCheck("daily", _weather_sources, _always, check_daily),
    PointCheck("daily.wind", _weather_sources, _always, check_daily_wind),
    PointCheck("daily.rain_probability", _weather_sources, _always, check_daily_rain_probability(1, 9)),
    PointCheck("daily.rain_probability_late", _weather_sources, _always, check_daily_rain_probability(10, 14)),
    PointCheck("hourly.hours", _weather_sources, _always, check_hourly_hours),
    PointCheck("hourly.fields", _weather_sources, _always, check_hourly_fields),
    PointCheck("pressure_history", _weather_sources, _always, check_list("pressure_history")),
    PointCheck("medium_hourly", _weather_sources, _always, check_list("medium_hourly")),
    PointCheck(
        "rain_nowcast",
        _fixed("meteofrance_piaf", "meteofrance_rain_nowcast", "meteofrance_radar_nowcast", "open_meteo_hd"),
        _always,
        check_rain_nowcast,
    ),
    PointCheck(
        "radar",
        _fixed("meteofrance_radar"),
        lambda p, now: in_france_box(p.lat, p.lon) or in_overseas_box(p.lat, p.lon),
        check_radar_at_point,
    ),
    PointCheck("short_term", _fixed("meteofrance_shortterm"), _france, check_run("short_term", SHORT_TERM_MAX_AGE_S)),
    PointCheck("probabilities", _fixed("meteofrance_ensemble"), _france, check_block("probabilities")),
    PointCheck(
        "storms",
        _fixed("meteofrance_lightning"),
        lambda p, now: in_arome_domain(p.lat, p.lon),
        check_run("storms", STORMS_MAX_AGE_S),
    ),
    PointCheck("air_quality", _fixed("open_meteo_aqi"), _always, check_air),
    PointCheck("pollens", _fixed("open_meteo_aqi"), lambda p, now: is_in_cams_europe(p.lat, p.lon), check_pollens),
    PointCheck("flood_risk", _fixed("open_meteo_flood"), _always, check_block("flood_risk")),
    PointCheck("space_weather", _fixed("noaa_swpc"), _always, check_space_weather),
    PointCheck("fires_nearby", _fixed("nasa_firms"), _always, check_block("fires_nearby")),
    PointCheck("drought", _fixed("vigieau"), lambda p, now: p.country in VIGIEAU_COUNTRIES, check_drought),
    PointCheck(
        "avalanche",
        _fixed("meteofrance_bra", "slf_avalanche", "euregio_avalanche", "nve_avalanche"),
        lambda p, now: p.avalanche_season and in_avalanche_season(now),
        check_avalanche,
    ),
)


def judge_point(report: Report, place: Place, point: dict[str, Any], health: dict[str, Any], now: float) -> None:
    states = provider_states(health)
    disabled = {d.get("provider_id") for d in health.get("disabled_sources") or []}
    for check in POINT_CHECKS:
        if not check.applies(place, now):
            report.add(check.name, place.key, "n/a")
            continue
        status, detail = check.run(place, point, now)
        if status == "EMPTY":
            sources = check.sources(place)
            if any(s in disabled for s in sources):
                status, detail = "n/a", "source turned off on the instance"
            else:
                down = [s for s in sources if states.get(s) is False]
                if down:
                    status, detail = "source down", f"{detail}; not healthy: {', '.join(down)}"
        report.add(check.name, place.key, status, detail)


def provider_states(health: dict[str, Any]) -> dict[str, bool]:
    """``provider_id`` -> healthy, from ``/v1/health`` (a source missing from it is neither healthy nor down: unknown)."""
    return {
        str(p.get("provider_id")): bool(p.get("healthy")) and p.get("circuit_state") != "OPEN"
        for p in health.get("providers") or []
        if isinstance(p, dict)
    }


# ---------------------------------------------------------------------------------------------------------------------
# Checks of the clocks of /v1/health and of the radar areas.


def judge_health(report: Report, health: dict[str, Any], now: float) -> None:
    clocks = (
        ("scheduler", (health.get("scheduler") or {}).get("last_run_utc"), SCHEDULER_MAX_AGE_S),
        ("towns_weather", (health.get("towns_weather") or {}).get("generated_utc"), TOWNS_MAX_AGE_S),
        (
            "vigilance_archive",
            (health.get("vigilance_archive") or {}).get("last_write_utc"),
            VIGILANCE_ARCHIVE_MAX_AGE_S,
        ),
        (
            "surf_forecast_archive",
            (health.get("surf_forecast_archive") or {}).get("last_write_utc"),
            SURF_ARCHIVE_MAX_AGE_S,
        ),
    )
    for name, epoch, max_age in clocks:
        age = _age(now, epoch)
        if age is None:
            report.add(f"health.{name}", "server", "EMPTY", "no time in /v1/health")
        elif age > max_age:
            report.add(f"health.{name}", "server", "FROZEN", f"last {round(age / 60)} min ago")
        else:
            report.add(f"health.{name}", "server", "ok")


def judge_radar(report: Report, area: str, answer: dict[str, Any], health: dict[str, Any], now: float) -> None:
    check = f"radar.{area}"
    frames = answer.get("frames") or []
    latest = answer.get("latest_utc") or (frames[-1].get("epoch") if frames and isinstance(frames[-1], dict) else None)
    age = _age(now, latest)
    if answer.get("status") == "ok" and age is not None and age <= RADAR_MAX_AGE_S:
        report.add(check, "server", "ok")
        return
    detail = f"status `{answer.get('status')}`" + ("" if age is None else f", newest image {round(age / 60)} min old")
    status = "FROZEN" if frames else "EMPTY"
    if provider_states(health).get("meteofrance_radar") is False:
        status, detail = "source down", f"{detail}; not healthy: meteofrance_radar"
    report.add(check, "server", status, detail)


# ---------------------------------------------------------------------------------------------------------------------
# Network.


def fetch_json(client: httpx.Client, path: str, params: Optional[dict[str, Any]] = None) -> Optional[dict[str, Any]]:
    """GET once, and once more after a 429 (waiting what ``Retry-After`` says, at most 60 s); ``None`` when there is no answer."""
    for attempt in (1, 2):
        try:
            response = client.get(path, params=params)
        except httpx.HTTPError:
            return None
        if response.status_code == 429 and attempt == 1:
            time.sleep(min(60.0, float(response.headers.get("Retry-After") or 10)))
            continue
        if response.status_code != 200:
            return None
        try:
            body = response.json()
        except ValueError:
            return None
        return body if isinstance(body, dict) else None
    return None


def run(
    client: httpx.Client, places: Iterable[Place], spacing_s: float, now: Optional[Callable[[], float]] = None
) -> Report:
    now = now or (lambda: time.time())
    report = Report()
    places = list(places)
    health = fetch_json(client, "/v1/health")
    if health is None:
        report.add("health", "server", "unreachable", "/v1/health did not answer")
        health = {}
    else:
        judge_health(report, health, now())
    for area in RADAR_AREAS:
        answer = fetch_json(client, f"/v1/radar/{area}")
        if answer is None:
            report.add(f"radar.{area}", "server", "unreachable", f"/v1/radar/{area} did not answer")
        else:
            judge_radar(report, area, answer, health, now())
    for index, place in enumerate(places):
        if index and spacing_s > 0:
            time.sleep(spacing_s)
        point = fetch_json(
            client, "/v1/point", {"lat": place.lat, "lon": place.lon, "compact": "false", "device_type": "web"}
        )
        if point is None:
            report.add("point", place.key, "unreachable", "/v1/point did not answer")
            continue
        judge_point(report, place, point, health, now())
    report.find_gone(p.key for p in places)
    return report


# ---------------------------------------------------------------------------------------------------------------------
# Output.

LETTER = {
    "ok": "A",
    "n/a": "B",
    "EMPTY": "**C**",
    "FROZEN": "**F**",
    "known": "c",
    "source down": "d",
    "unreachable": "?",
}


def summary_markdown(report: Report, places: Iterable[Place]) -> str:
    """The matrix of the audit (A data, B absent by design, C empty with a healthy source), with F (frozen), c (known defect),
    d (source down) and ? (no answer), then the details."""
    places = list(places)
    checks = [c.name for c in POINT_CHECKS]
    cell = {(o.check, o.place): o for o in report.outcomes}
    lines = [
        "## Served points",
        "",
        "A data · B absent by design · **C** empty although its sources are healthy · **F** frozen · c known defect · "
        "d source down · ? no answer",
        "",
        "| Place | " + " | ".join(f"`{c}`" for c in checks) + " |",
        "|---|" + "---|" * len(checks),
    ]
    for place in places:
        row = [LETTER.get(cell[(c, place.key)].status, "") if (c, place.key) in cell else "?" for c in checks]
        lines.append(f"| {place.name} | " + " | ".join(row) + " |")
    lines.append("")
    server = [o for o in report.outcomes if o.place == "server"]
    if server:
        lines.append("| Server | " + " | ".join(f"`{o.check}` {LETTER.get(o.status, '')}" for o in server) + " |")
        lines.append("|---|" + "---|" * len(server))
        lines.append("")
    details = [o for o in report.outcomes if o.status not in ("ok", "n/a")]
    if details:
        lines.append("### Details")
        lines.extend(f"- {o.status} `{o.check}` {o.place}: {o.detail}" for o in details)
    if report.gone:
        lines.append("")
        lines.append("### Known defects no longer seen (remove them from `KNOWN`)")
        lines.extend(f"- `{check}` {place}: {note}" for (check, place), note in report.gone)
    return "\n".join(lines) + "\n"


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--base-url", default=os.environ.get("VIGIE_CHECK_BASE_URL", DEFAULT_BASE_URL))
    parser.add_argument("--spacing", type=float, default=DEFAULT_SPACING_S, help="seconds between two /v1/point")
    parser.add_argument("--only", nargs="*", help="keys of the places to ask (default: all 12)")
    parser.add_argument("--strict", action="store_true", help="fail when the instance does not answer")
    args = parser.parse_args(argv)
    places = [p for p in PLACES if not args.only or p.key in args.only]
    contact = os.environ.get("VIGIE_CONTACT", "")
    headers = {"User-Agent": "vigie-served-points-check" + (f" (+{contact})" if contact else "")}
    with httpx.Client(base_url=args.base_url, timeout=TIMEOUT_S, headers=headers, follow_redirects=True) as client:
        report = run(client, places, args.spacing)
    for o in report.outcomes:
        if o.status != "n/a":
            print(f"{o.status:12} {o.check:28} {o.place:16} {o.detail}")
    for (check, place), note in report.gone:
        print(f"{'gone':12} {check:28} {place:16} {note}")
    summary = summary_markdown(report, places)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write(summary)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        for o in report.failures():
            print(f"::error title={o.status} {o.check}::{o.place}: {o.detail}")
        for (check, place), note in report.gone:
            print(f"::warning title=gone {check}::{place}: {note} (remove it from KNOWN)")
    failures = report.failures()
    print(
        f"\n{len(failures)} new empty or frozen, {sum(o.status == 'known' for o in report.outcomes)} known, "
        f"{sum(o.status == 'source down' for o in report.outcomes)} with a source down, {len(report.unreachable())} unreachable"
    )
    if failures or (args.strict and report.unreachable()):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
