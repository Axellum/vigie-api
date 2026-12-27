"""Build the seabed profiles of the surf spots of Nouvelle-Aquitaine (``app/data/surf-seabed-profiles.json.gz``).

The profile of a spot is the height of the ground along a line perpendicular to the coast (``facing_deg``), from 100 m inland to
500 m out to sea every 5 m, read in the one-metre digital terrain model of **Litto3D Nouvelle-Aquitaine 2020-2022** (Shom and IGN,
airborne lidar, Licence Ouverte 2.0). Five parallel profiles 75 m apart are kept for each spot, because one profile can mislead.

Nothing is fetched at run time: this script is run by hand, one archive at a time, and writes the bundled file once::

    python tools/build_seabed_profiles.py --work-dir WORK_FOLDER                # all spots, resumable
    python tools/build_seabed_profiles.py --work-dir DIR --only-spot capbreton-plage-centrale --max-archives 1

How it keeps the disk empty: each archive (a 5 km square, 0.1 to 2.3 GB, 7z) is downloaded alone into ``--work-dir``, its MD5 is
compared with the one of the Shom download list, only the one-metre ``*_MNT_*.asc`` files are extracted (about 0.15 GB), the
profiles of the spots in it are read, and the archive and the extracted files are deleted. A spot whose profiles cross two squares
is finished from the few kilometre tiles kept in ``tiles/`` (int16 decimetres). ``state.json`` records what is done, so a run that
stops starts again where it was. The peak is the largest archive plus about 0.2 GB.

Values are decimetres (integers) above **IGN69**, the legal altitude system of the land, not the hydrographic zero: a depth below the
chart datum is not this number. ``null`` is a point without data: it is never filled in. The file also names, per spot, indicators
worked out by Vigie from the profiles (``derived``); they say what the survey of 2020-2022 shows, not the sea of today.

Credit: ``Shom - IGN, 2025. https://doi.org/10.17183/LITTO3D_NAQ_2020_2022`` (Licence Ouverte 2.0, not for navigation).
Notice: ``app/data/surf-seabed-profiles.NOTICE.md``. The code keeps its own licence.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
SPOTS = REPO_ROOT / "app" / "data" / "surf-spots.json"
OUTPUT = REPO_ROOT / "app" / "data" / "surf-seabed-profiles.json.gz"
GROUP = "LITTO3D_NAQ_2020_2022_PACK_DL"
DOWNLOAD = "https://services.data.shom.fr/INSPIRE/telechargement/prepackageGroup/" + GROUP + "/prepackage"
GROUP_LIST = "https://services.data.shom.fr/INSPIRE/telechargement/prepackageGroup/" + GROUP
USER_AGENT = "vigie-api-build-tool (open data, one archive at a time)"
CREDIT = "Shom - IGN, 2025. https://doi.org/10.17183/LITTO3D_NAQ_2020_2022"
EARTH_RADIUS_M = 6371000.0

FROM_M = -100
TO_M = 500
STEP_M = 5
OFFSETS_M = (-150, -75, 0, 75, 150)
NODATA = -99999.0
STEP_JUMP_M = 0.6  # a jump this high in 5 m (offshore of 80 m) is a seam or an artefact, not a bar
BAR_MIN_M = 0.3
TILE = 1000  # the Litto3D kilometre tile, in metres (Lambert-93)

Tile = tuple[int, int]  # lower-left corner, Lambert-93 metres (x, y)


# ---------------------------------------------------------------------------------------------------------------- geometry


def lambert93(lat: float, lon: float) -> tuple[float, float]:
    """RGF93 / Lambert-93 (EPSG:2154) from latitude and longitude, GRS80 ellipsoid (WGS84 differs by under a metre)."""
    a = 6378137.0
    e = math.sqrt(0.00669438002290)
    p0, p1, p2, l0 = (math.radians(v) for v in (46.5, 44.0, 49.0, 3.0))

    def m(p: float) -> float:
        return math.cos(p) / math.sqrt(1 - e * e * math.sin(p) ** 2)

    def t(p: float) -> float:
        return math.tan(math.pi / 4 - p / 2) / ((1 - e * math.sin(p)) / (1 + e * math.sin(p))) ** (e / 2)

    n = (math.log(m(p1)) - math.log(m(p2))) / (math.log(t(p1)) - math.log(t(p2)))
    f = m(p1) / (n * t(p1) ** n)
    r0 = a * f * t(p0) ** n
    r = a * f * t(math.radians(lat)) ** n
    theta = n * (math.radians(lon) - l0)
    return 700000.0 + r * math.sin(theta), 6600000.0 + r0 - r * math.cos(theta)


def destination(lat: float, lon: float, bearing_deg: float, dist_m: float) -> tuple[float, float]:
    """Point reached from ``lat, lon`` after ``dist_m`` metres on ``bearing_deg`` (small distances: flat-earth)."""
    b = math.radians(bearing_deg)
    return (
        lat + math.degrees(dist_m * math.cos(b) / EARTH_RADIUS_M),
        lon + math.degrees(dist_m * math.sin(b) / (EARTH_RADIUS_M * math.cos(math.radians(lat)))),
    )


def profile_points(lat: float, lon: float, facing_deg: float) -> list[list[tuple[float, float]]]:
    """Lambert-93 points of the profiles: one list per offset of ``OFFSETS_M``, one point each ``STEP_M`` from ``FROM_M`` to ``TO_M``.

    The axis points to the sea (``facing_deg``); the parallel profiles are shifted along the beach, perpendicular to that axis,
    and the grid north of Lambert-93 is taken into account by measuring the axis in the projection itself.
    """
    x0, y0 = lambert93(lat, lon)
    la, lo = destination(lat, lon, facing_deg, 100.0)
    xa, ya = lambert93(la, lo)
    norm = math.hypot(xa - x0, ya - y0)
    ux, uy = (xa - x0) / norm, (ya - y0) / norm
    vx, vy = -uy, ux
    return [
        [(x0 + u * ux + v * vx, y0 + u * uy + v * vy) for u in range(FROM_M, TO_M + 1, STEP_M)]
        for v in OFFSETS_M
    ]


def tile_of(x: float, y: float) -> Tile:
    return (int(x // TILE) * TILE, int(y // TILE) * TILE)


def archive_of(tile: Tile) -> str:
    """Name of the 5 km archive holding a kilometre tile: ``XXXX_YYYY`` with the west edge and the NORTH edge, in km.

    Read on the archives of Capbreton (``0340_6295`` holds the tiles from y = 6290 to 6295 km) and of Hossegor (``0340_6300``)."""
    return f"{(tile[0] // 5000) * 5:04d}_{(tile[1] // 5000) * 5 + 5:04d}"


# -------------------------------------------------------------------------------------------------------------- the profile


def read_asc(path: Path) -> Optional[tuple[Tile, Any]]:
    """The lower-left corner and the grid (rows from the north) of a Litto3D one-metre ASCII grid; ``None`` when it is not 1 km x 1 m."""
    with path.open("r", encoding="ascii") as handle:
        header = {k.lower(): float(v) for k, v in (handle.readline().split() for _ in range(6))}
    if int(header["ncols"]) != TILE or int(header["nrows"]) != TILE or header["cellsize"] != 1.0:
        return None
    grid = np.loadtxt(path, skiprows=6, dtype=np.float32)
    grid[grid == NODATA] = np.nan
    # the header gives the CENTRE of the lower-left cell (x.0, y.0 + 0.5 m in the files read): the tile corner is the kilometre
    return (int(round(header["xllcenter"])) // TILE * TILE, int(math.floor(header["yllcenter"])) // TILE * TILE), grid


def height(tiles: dict[Tile, Any], x: float, y: float) -> Optional[float]:
    """Height in metres at a Lambert-93 point (nearest cell), ``None`` where the tile is not there or has no value."""
    key = tile_of(x, y)
    grid = tiles.get(key)
    if grid is None:
        return None
    value = float(grid[TILE - 1 - int(y - key[1]), int(x - key[0])])
    return None if math.isnan(value) else value


def profiles_of(points: list[list[tuple[float, float]]], tiles: dict[Tile, Any]) -> list[list[Optional[int]]]:
    """The profiles in decimetres (integers), ``None`` for a point without data; nothing is interpolated."""
    out: list[list[Optional[int]]] = []
    for line in points:
        row: list[Optional[int]] = []
        for x, y in line:
            h = height(tiles, x, y)
            row.append(None if h is None else int(round(h * 10)))
        out.append(row)
    return out


def _crossing(values: list[Optional[int]], level_dm: int) -> Optional[float]:
    """Distance (m, from the spot) of the first descent through ``level_dm``, linear between two points; ``None`` if there is none."""
    for i in range(len(values) - 1):
        a, b = values[i], values[i + 1]
        if a is None or b is None:
            continue
        if a > level_dm >= b and a != b:
            return FROM_M + STEP_M * (i + (a - level_dm) / (a - b))
    return None


def _median(values: list[float]) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def has_step(values: list[Optional[int]], first: int = (80 - FROM_M) // STEP_M, last: Optional[int] = None) -> bool:
    """True when two points 5 m apart, from index ``first`` (80 m offshore by default) to ``last``, differ by ``STEP_JUMP_M`` or more.

    Such a jump is a seam between two years of survey, an edge of the lidar or a sudden drop, not a bar."""
    for i in range(first, (len(values) if last is None else min(last, len(values))) - 1):
        a, b = values[i], values[i + 1]
        if a is not None and b is not None and abs(b - a) >= STEP_JUMP_M * 10:
            return True
    return False


def bar_of(values: list[Optional[int]]) -> Optional[dict[str, float]]:
    """A bar: the highest local crest between 80 and 400 m that rises at least ``BAR_MIN_M`` above the trough before it.

    A crest is not read as a bar when a jump of ``STEP_JUMP_M`` or more between two points 5 m apart lies between its trough and
    30 m past it: that is a seam between two years of survey, an edge of the lidar or a sudden drop, not a bar. A drop farther out,
    or on the other side of the beach, does not count.
    """
    low = (80 - FROM_M) // STEP_M
    high = (400 - FROM_M) // STEP_M
    best: Optional[dict[str, float]] = None
    for k in range(low + 2, high - 1):
        v = values[k]
        if v is None:
            continue
        window = [x for x in values[max(low, k - 4) : k + 5] if x is not None]
        if v != max(window):
            continue
        before = [(x, j) for j, x in enumerate(values[low : k + 1], low) if x is not None]
        if not before:
            continue
        trough, j = min(before)
        amplitude = (v - trough) / 10
        if amplitude >= BAR_MIN_M and not has_step(values, j, k + 7) and (best is None or amplitude > best["amplitude_m"]):
            best = {"amplitude_m": round(amplitude, 2), "crest_m": FROM_M + STEP_M * k, "trough_m": FROM_M + STEP_M * j}
    return best


def indicators_of(profiles: list[list[Optional[int]]]) -> dict[str, Any]:
    """What Vigie works out from the five profiles (all of it is ours, from the survey of 2020-2022)."""
    complete = [p for p in profiles if sum(v is None for v in p) <= len(p) // 10]
    shore = [c for c in (_crossing(p, 0) for p in profiles) if c is not None]
    slopes: list[float] = []
    for p in profiles:
        top, bottom = _crossing(p, 0), _crossing(p, -30)
        if top is not None and bottom is not None and bottom > top:
            slopes.append(3.0 / (bottom - top) * 100)
    depth5 = [c for c in (_crossing(p, -50) for p in profiles) if c is not None]
    jumps = sum(1 for p in profiles if has_step(p))
    bars = [b for b in (bar_of(p) for p in profiles) if b is not None]
    missing = sum(v is None for p in profiles for v in p)
    return {
        "shoreline_m": None if not shore else round(_median(shore) or 0),
        "upper_slope_pct": None if not slopes else round(_median(slopes) or 0, 1),
        "distance_to_minus5_m": None if not depth5 else round(_median(depth5) or 0),
        "profiles_with_bar": len(bars),
        "bar_amplitude_m": None if not bars else round(_median([b["amplitude_m"] for b in bars]) or 0, 2),
        "bar_crest_m": None if not bars else round(_median([float(b["crest_m"]) for b in bars]) or 0),
        "profiles_with_step": jumps,
        "profiles_complete": len(complete),
        "missing_values": missing,
    }


# ------------------------------------------------------------------------------------------------------------ the archives


def md5_of(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def archive_listing(client: httpx.Client, name: str) -> Optional[dict[str, Any]]:
    """The download list of one archive (name, size, MD5), ``None`` when the Shom has no such archive."""
    answer = client.get(f"{DOWNLOAD}/{name}")
    if answer.status_code == 404:
        return None
    answer.raise_for_status()
    files = answer.json().get("downloadFiles") or []
    return files[0] if files else None


def download(client: httpx.Client, name: str, listing: dict[str, Any], target: Path) -> None:
    """Download ``name`` to ``target`` (resumes a partial file), then check the size and the MD5 of the Shom list."""
    url = f"{DOWNLOAD}/{name}/file/{listing['fileName']}"
    size = int(listing["fileSize"])
    for attempt in range(5):
        have = target.stat().st_size if target.exists() else 0
        if have > size:
            target.unlink()
            have = 0
        if have < size:
            headers = {"Range": f"bytes={have}-"} if have else {}
            try:
                with client.stream("GET", url, headers=headers, timeout=httpx.Timeout(60.0, read=120.0)) as response:
                    response.raise_for_status()
                    with target.open("ab" if have and response.status_code == 206 else "wb") as handle:
                        for chunk in response.iter_bytes(1 << 20):
                            handle.write(chunk)
            except (httpx.HTTPError, OSError) as exc:
                print(f"  {name}: attempt {attempt + 1} stopped ({exc}), resuming", flush=True)
                time.sleep(10 * (attempt + 1))
                continue
        if target.stat().st_size == size:
            break
    if target.stat().st_size != size:
        raise RuntimeError(f"{name}: {target.stat().st_size} bytes instead of {size}")
    if md5_of(target) != listing["fileMd5"]:
        target.unlink()
        raise RuntimeError(f"{name}: MD5 differs from the Shom list")


def extract_mnt(sevenzip: str, archive: Path, into: Path) -> int:
    """Extract only the one-metre grids (``*_MNT_*.asc``); the 5 m grids and the point clouds stay in the archive."""
    into.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [sevenzip, "x", "-y", f"-o{into}", str(archive), "*_MNT_*.asc", "-r"], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise RuntimeError(f"7-Zip failed on {archive.name}: {result.stdout[-300:]} {result.stderr[-300:]}")
    return len(list(into.rglob("*_MNT_*.asc")))


def load_tiles(folder: Path, wanted: Optional[set[Tile]] = None) -> dict[Tile, Any]:
    tiles: dict[Tile, Any] = {}
    for path in sorted(folder.rglob("*_MNT_*.asc")):
        got = read_asc(path)
        if got is not None and (wanted is None or got[0] in wanted):
            tiles[got[0]] = got[1]
    return tiles


# ------------------------------------------------------------------------------------------------------------------ the run


def load_spots(only: Optional[str]) -> list[dict[str, Any]]:
    spots = json.loads(SPOTS.read_text(encoding="utf-8"))["spots"]
    return [s for s in spots if only is None or s["id"] == only]


def plan(spots: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """For each spot: its profile points, the kilometre tiles they touch and the archives of those tiles."""
    out: dict[str, dict[str, Any]] = {}
    for spot in spots:
        points = profile_points(spot["lat"], spot["lon"], spot["facing_deg"])
        tiles = {tile_of(x, y) for line in points for x, y in line}
        out[spot["id"]] = {"points": points, "tiles": tiles, "archives": sorted({archive_of(t) for t in tiles})}
    return out


def save_state(path: Path, state: dict[str, Any]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--work-dir", type=Path, required=True, help="scratch folder (one archive at a time, then emptied)")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--sevenzip", default=r"C:\Program Files\7-Zip\7z.exe", help="path of 7-Zip (7z)")
    parser.add_argument("--only-spot", default=None, help="one spot id (a trial)")
    parser.add_argument("--max-archives", type=int, default=0, help="stop after this many archives (0 = all)")
    parser.add_argument(
        "--centre-archives-only",
        action="store_true",
        help="read only the archives that hold a spot's own point; a spot whose profiles reach a neighbouring archive waits for a later run",
    )
    parser.add_argument("--min-free-gb", type=float, default=6.0, help="refuse to download below this free space")
    args = parser.parse_args(argv)

    work = args.work_dir
    (work / "tiles").mkdir(parents=True, exist_ok=True)
    state_path = work / "state.json"
    state: dict[str, Any] = (
        json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {"archives": {}, "spots": {}, "stats": {}}
    )
    spots = load_spots(args.only_spot)
    where = plan(spots)
    client = httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=60.0)

    group = client.get(GROUP_LIST)
    group.raise_for_status()
    existing = {r["prepackageName"] for r in group.json()["prepackageResources"]}
    # a spot is in the product when the archive of its centre exists; the others stay out (the file does not name them)
    mine = {sid: w for sid, w in where.items() if archive_of(tile_of(*w["points"][2][-FROM_M // STEP_M])) in existing}
    print(f"{len(mine)} of {len(spots)} spots lie in an archive of the Shom list ({len(existing)} archives)", flush=True)

    single: dict[str, list[str]] = {}
    multi: dict[str, dict[str, Any]] = {}
    for sid, w in mine.items():
        found = [a for a in w["archives"] if a in existing]
        if len(found) == 1:
            single.setdefault(found[0], []).append(sid)
        else:
            multi[sid] = {"archives": found}
    centre_archives = {archive_of(tile_of(*w["points"][2][-FROM_M // STEP_M])) for w in mine.values()}
    needed_archives = sorted(set(single) | {a for m in multi.values() for a in m["archives"]})
    if args.centre_archives_only:
        needed_archives = [a for a in needed_archives if a in centre_archives]
    print(f"{len(needed_archives)} archives to read, {len(multi)} spots cross two or more", flush=True)

    done_count = 0
    for name in needed_archives:
        if state["archives"].get(name) == "done":
            continue
        if args.max_archives and done_count >= args.max_archives:
            break
        listing = archive_listing(client, name)
        if listing is None:
            state["archives"][name] = "absent"
            save_state(state_path, state)
            continue
        if shutil.disk_usage(work).free < args.min_free_gb * 1e9:
            print("not enough free space, stopping", flush=True)
            break
        started = time.time()
        archive = work / listing["fileName"]
        extracted = work / f"mnt_{name}"
        try:
            download(client, name, listing, archive)
            downloaded = time.time() - started
            count = extract_mnt(args.sevenzip, archive, extracted)
            tiles = load_tiles(extracted)
            mine_here = single.get(name, [])
            for sid in mine_here:
                state["spots"][sid] = {"archive": name, "profiles": profiles_of(mine[sid]["points"], tiles)}
            for sid, info in multi.items():
                if name in info["archives"]:
                    for key in mine[sid]["tiles"] & set(tiles):
                        np.save(work / "tiles" / f"{key[0]}_{key[1]}.npy", np.round(tiles[key] * 10).astype("float32"))
            state["archives"][name] = "done"
            state["stats"][name] = {
                "bytes": int(listing["fileSize"]),
                "download_s": round(downloaded, 1),
                "total_s": round(time.time() - started, 1),
                "grids": count,
                "spots": len(mine_here),
            }
        finally:
            archive.unlink(missing_ok=True)
            shutil.rmtree(extracted, ignore_errors=True)
        save_state(state_path, state)
        done_count += 1
        print(f"{name}: {listing['fileSize'] / 1e9:.2f} GB, {state['stats'][name]['total_s']} s, {len(mine_here)} spots, "
              f"{count} grids; {done_count}/{len(needed_archives)}", flush=True)

    # the spots whose profiles cross two squares, from the tiles kept
    for sid, info in multi.items():
        if all(state["archives"].get(a) in ("done", "absent") for a in info["archives"]) and sid not in state["spots"]:
            cache = {}
            for key in mine[sid]["tiles"]:
                f = work / "tiles" / f"{key[0]}_{key[1]}.npy"
                if f.exists():
                    cache[key] = np.load(f) / 10.0
            state["spots"][sid] = {"archive": "+".join(info["archives"]), "profiles": profiles_of(mine[sid]["points"], cache)}
    save_state(state_path, state)

    missing = [sid for sid in mine if sid not in state["spots"]]
    if missing:
        print(f"{len(missing)} spots not done yet; run again to finish ({', '.join(missing[:5])}...)", flush=True)
        return 2

    out_spots: dict[str, Any] = {}
    for sid in mine:
        entry = state["spots"][sid]
        out_spots[sid] = {"archive": entry["archive"], "profiles": entry["profiles"], "derived": indicators_of(entry["profiles"])}
    document = {
        "built_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "Litto3D Nouvelle-Aquitaine 2020-2022 (Shom - IGN), one-metre digital terrain model, airborne lidar",
        "licence": "Licence Ouverte 2.0 (Etalab, April 2017)",
        "attribution": CREDIT,
        "survey": "2020-2022 (September-October 2020, August-October 2021, April-June 2022)",
        "vertical_reference": "IGN69 (legal altitude system of the land), not the hydrographic zero",
        "not_for_navigation": True,
        "profile": {"from_m": FROM_M, "to_m": TO_M, "step_m": STEP_M, "offsets_m": list(OFFSETS_M), "unit": "decimetre", "null": "no data"},
        "derived": (
            "`derived` is worked out by Vigie from the profiles (shoreline = where the profile goes down through 0 m IGN69; "
            "upper slope from 0 to -3 m; bar = a crest of 0.3 m or more above the trough before it, between 80 and 400 m, "
            "profiles with a jump of 0.6 m in 5 m left out); medians over the five profiles"
        ),
        "spots": out_spots,
    }
    raw = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    args.output.write_bytes(gzip.compress(raw, 9, mtime=0))
    print(f"wrote {args.output} ({args.output.stat().st_size} bytes gzipped, {len(raw)} raw) for {len(out_spots)} spots", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
