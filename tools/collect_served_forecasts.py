#!/usr/bin/env python3
"""Keep, twice a day, the forecast Vigie serves and two free forecasts that nobody archives, for the forecast bench.

The bench (``tools/bench_forecasts.py``) scores the past runs that Open-Meteo archives. Three forecasts have no
archive: the one ``/v1/point`` serves (its own choice of model, with what the server adds), MET Norway's
Locationforecast and the MOSMIX of the DWD. Keeping them as they are published is the only way to score them later.
This script asks each of them for the points of a list and writes the answers as they came, compressed, one folder
per run:

    <out>/<YYYY-MM-DD>/<HH>Z/vigie/<key>.json.gz
    <out>/<YYYY-MM-DD>/<HH>Z/metno/<key>.json.gz
    <out>/<YYYY-MM-DD>/<HH>Z/mosmix/<key>.kmz
    <out>/<YYYY-MM-DD>/<HH>Z/run.json        what was asked, what answered, how long it took

``/v1/point`` is asked without ``elevation``, as the app, the card of Home Assistant and Meridien ask it for a place:
the weather of the cell of the forecast, the one most users read.

Standard library only, so that it runs on a server with its system Python.

    python tools/collect_served_forecasts.py points --bench-points <cache>/points.json \\
        --mosmix-catalogue mosmix_stationskatalog.cfg --out served_points.json
    python tools/collect_served_forecasts.py collect --points served_points.json --out <folder> \\
        [--vigie-url http://127.0.0.1:8082]

``collect`` exits 0 when every source answered for at least nine points in ten, 1 otherwise (the run is kept anyway).
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional, Sequence

VIGIE_URL = "https://vigie.auxfilsdesidees.fr"
METNO_URL = "https://api.met.no/weatherapi/locationforecast/2.0/complete"
MOSMIX_URL = "https://opendata.dwd.de/weather/local_forecasts/mos/MOSMIX_L/single_stations/{station}/kml/MOSMIX_L_LATEST_{station}.kmz"
# MET Norway asks for a User-Agent that names the application and a way to reach it (its terms of service).
USER_AGENT = "vigie-api collect_served_forecasts (forecast bench) https://vigie.auxfilsdesidees.fr"
TIMEOUT_S = 60.0
PAUSE_S = 0.25  # between two requests to one source: four a second at most, far under MET Norway's twenty
RETRIES = 2
SOURCES = ("vigie", "metno", "mosmix")
MIN_SHARE_OK = 0.9

MF_STATIONS = 35  # Meteo-France stations kept besides the airports, about 150 points in all
MOSMIX_MAX_KM = 3.0  # a Meteo-France station takes the MOSMIX of a station of the catalogue this close
MOSMIX_MAX_DZ_M = 100.0


# ---------------------------------------------------------------------------------------------------------------------
# The points
# ---------------------------------------------------------------------------------------------------------------------


def icao_of(key: str) -> str:
    """The ICAO code of an airport of the bench: the IEM writes the airports of the United States with three letters."""
    return "K" + key if len(key) == 3 else key


def degrees_minutes(text: str) -> float:
    """A position of the MOSMIX catalogue: ``49.01`` is 49 degrees and 1 minute, ``-8.40`` is minus 8 degrees 40."""
    value = float(text)
    sign = -1.0 if value < 0 else 1.0
    whole = math.floor(abs(value) + 1e-9)
    minutes = round((abs(value) - whole) * 100.0, 4)
    return sign * (whole + minutes / 60.0)


def read_mosmix_catalogue(text: str) -> list[dict[str, Any]]:
    """The stations of ``mosmix_stationskatalog.cfg``: fixed columns ID, ICAO, NAME, LAT, LON, ELEV."""
    stations = []
    for line in text.splitlines():
        if len(line) < 50 or not line[:5].strip() or line.startswith(("ID", "-----")):
            continue
        ident, icao = line[0:5].strip(), line[6:10].strip()
        parts = line[32:].split()
        if len(parts) < 3:
            continue
        try:
            lat, lon, elev = degrees_minutes(parts[0]), degrees_minutes(parts[1]), float(parts[2])
        except ValueError:
            continue
        stations.append(
            {"id": ident, "icao": "" if icao.startswith("-") else icao, "lat": lat, "lon": lon, "alt": elev}
        )
    return stations


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi, dlmb = phi2 - phi1, math.radians(lon2 - lon1)
    h = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))


def mosmix_station(point: Mapping[str, Any], catalogue: Sequence[Mapping[str, Any]]) -> str:
    """The MOSMIX station of a point: by ICAO code for an airport, the nearest close one for a Meteo-France station."""
    if point["source"] == "iem":
        icao = icao_of(point["key"])
        return next((s["id"] for s in catalogue if s["icao"] == icao), "")
    best, best_km = "", MOSMIX_MAX_KM
    for station in catalogue:
        if abs(station["alt"] - point["alt"]) > MOSMIX_MAX_DZ_M:
            continue
        km = distance_km(point["lat"], point["lon"], station["lat"], station["lon"])
        if km <= best_km:
            best, best_km = station["id"], km
    return best


def spread_order(key: str) -> int:
    """The order of the bench (``crc32`` of the key): the first stations of a group are a sample of the group."""
    return zlib.crc32(key.encode("utf-8"))


def served_points(
    bench_points: Sequence[Mapping[str, Any]], catalogue: Sequence[Mapping[str, Any]], mf_stations: int = MF_STATIONS
) -> list[dict[str, Any]]:
    """Every airport of the bench and a sample of its Meteo-France stations, each with its MOSMIX station or ``""``."""
    airports = [p for p in bench_points if p["source"] == "iem"]
    stations = sorted((p for p in bench_points if p["source"] == "mf"), key=lambda p: spread_order(p["key"]))
    chosen = [*airports, *stations[:mf_stations]]
    keep = ("key", "name", "group", "region", "lat", "lon", "alt", "tz", "source")
    return [{**{k: p[k] for k in keep}, "mosmix": mosmix_station(p, catalogue)} for p in chosen]


# ---------------------------------------------------------------------------------------------------------------------
# The requests
# ---------------------------------------------------------------------------------------------------------------------


def vigie_request(base: str, point: Mapping[str, Any]) -> str:
    query = {"lat": f"{point['lat']:.4f}", "lon": f"{point['lon']:.4f}", "compact": "false", "max_hazards": "1"}
    return f"{base.rstrip('/')}/v1/point?{urllib.parse.urlencode(query)}"


def metno_request(point: Mapping[str, Any]) -> str:
    # Four decimals at most (terms of MET Norway), the altitude as a whole number of metres.
    query = {"lat": f"{point['lat']:.4f}", "lon": f"{point['lon']:.4f}", "altitude": str(int(round(point["alt"])))}
    return f"{METNO_URL}?{urllib.parse.urlencode(query)}"


def mosmix_request(point: Mapping[str, Any]) -> Optional[str]:
    return MOSMIX_URL.format(station=point["mosmix"]) if point.get("mosmix") else None


def requests_of(point: Mapping[str, Any], vigie_url: str) -> dict[str, Optional[str]]:
    return {"vigie": vigie_request(vigie_url, point), "metno": metno_request(point), "mosmix": mosmix_request(point)}


def target_path(run_dir: Path, source: str, key: str) -> Path:
    return run_dir / source / (f"{key}.kmz" if source == "mosmix" else f"{key}.json.gz")


def run_folder(out: Path, now: datetime) -> Path:
    return out / now.strftime("%Y-%m-%d") / now.strftime("%HZ")


Fetcher = Callable[[str], bytes]


def http_get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as answer:  # noqa: S310 - the URLs are built here
        return answer.read()


def fetch_with_retries(fetch: Fetcher, url: str, sleep: Callable[[float], None]) -> tuple[Optional[bytes], str]:
    """The body, or ``None`` and the reason; a 4xx other than 429 is not asked again."""
    reason = ""
    for attempt in range(RETRIES + 1):
        try:
            return fetch(url), ""
        except urllib.error.HTTPError as error:
            reason = f"HTTP {error.code}"
            if 400 <= error.code < 500 and error.code != 429:
                break
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            reason = type(error).__name__
        if attempt < RETRIES:
            sleep(5.0 * (attempt + 1))
    return None, reason


def check_body(source: str, body: bytes) -> str:
    """Why an answer that came back cannot be kept, or ``""``."""
    if source == "mosmix":
        return "" if body[:2] == b"PK" else "not a kmz"
    try:
        data = json.loads(body)
    except ValueError:
        return "not JSON"
    if source == "vigie" and not (isinstance(data, dict) and data.get("hourly") and data.get("daily")):
        return "no hourly or daily"
    if source == "metno" and not (isinstance(data, dict) and data.get("properties", {}).get("timeseries")):
        return "no timeseries"
    return ""


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def collect(
    points: Sequence[Mapping[str, Any]],
    out: Path,
    vigie_url: str = VIGIE_URL,
    fetch: Fetcher = http_get,
    now: Optional[datetime] = None,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Ask the three sources for every point; write each good answer, then ``run.json``. Returns the summary."""
    started = now or datetime.now(timezone.utc)
    run_dir = run_folder(out, started)
    clock = time.monotonic()
    counts = {s: {"asked": 0, "ok": 0, "failed": 0} for s in SOURCES}
    failures: list[dict[str, str]] = []
    for point in points:
        for source, url in requests_of(point, vigie_url).items():
            if url is None:
                continue
            counts[source]["asked"] += 1
            body, reason = fetch_with_retries(fetch, url, sleep)
            if body is not None:
                reason = check_body(source, body)
            if body is None or reason:
                counts[source]["failed"] += 1
                failures.append({"key": point["key"], "source": source, "reason": reason})
                log(f"{point['key']} {source}: {reason}")
            else:
                data = body if source == "mosmix" else gzip.compress(body, mtime=0)
                write_atomic(target_path(run_dir, source, point["key"]), data)
                counts[source]["ok"] += 1
            sleep(PAUSE_S)
    summary = {
        "started_utc": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seconds": round(time.monotonic() - clock, 1),
        "vigie_url": vigie_url,
        "points": len(points),
        "counts": counts,
        "failures": failures,
    }
    write_atomic(run_dir / "run.json", json.dumps(summary, indent=1).encode("utf-8"))
    log(f"{run_dir}: " + ", ".join(f"{s} {c['ok']}/{c['asked']}" for s, c in counts.items()))
    return summary


def healthy(summary: Mapping[str, Any]) -> bool:
    return all(c["asked"] == 0 or c["ok"] >= MIN_SHARE_OK * c["asked"] for c in summary["counts"].values())


# ---------------------------------------------------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------------------------------------------------


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_points = sub.add_parser("points", help="write the list of points")
    p_points.add_argument("--bench-points", type=Path, required=True, help="points.json of the bench's cache")
    p_points.add_argument("--mosmix-catalogue", type=Path, required=True, help="mosmix_stationskatalog.cfg of the DWD")
    p_points.add_argument("--mf-stations", type=int, default=MF_STATIONS)
    p_points.add_argument("--out", type=Path, required=True)
    p_collect = sub.add_parser("collect", help="ask the three sources for every point")
    p_collect.add_argument("--points", type=Path, required=True)
    p_collect.add_argument("--out", type=Path, required=True)
    p_collect.add_argument("--vigie-url", default=VIGIE_URL)
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "points":
        bench = json.loads(args.bench_points.read_text(encoding="utf-8"))
        catalogue = read_mosmix_catalogue(args.mosmix_catalogue.read_text(encoding="latin-1"))
        chosen = served_points(bench, catalogue, args.mf_stations)
        args.out.write_text(json.dumps(chosen, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        with_mosmix = sum(1 for p in chosen if p["mosmix"])
        print(f"{len(chosen)} points, {with_mosmix} with a MOSMIX station, written to {args.out}")
        return 0

    points = json.loads(args.points.read_text(encoding="utf-8"))
    summary = collect(points, args.out, args.vigie_url)
    return 0 if healthy(summary) else 1


if __name__ == "__main__":
    sys.exit(main())
