"""Measure Météo-France HYCOM2D storm surge at high water against SHOM REFMAR gauges (ADR 0056).

    python tools/measure_surge_high_water.py fetch --cache-dir DIR            # download the HYCOM2D runs still published
    python tools/measure_surge_high_water.py score --cache-dir DIR            # score them, print the report
    python tools/measure_surge_high_water.py score --cache-dir DIR --write    # and write docs/measurements/surge-high-water-2026-11.md

ADR 0025 scored the hourly sea level. A flooding warning needs something narrower: how high each high water will
be compared with the astronomical tide, the *skew surge* (highest observed level of a tidal cycle minus the highest
predicted tide of that cycle, whatever their timing). This tool scores that quantity, at lead times up to four days,
on runs that ADR 0025 never saw, with ADR 0025's calibration frozen (no refit on the scored weeks).

The protocol and the acceptance criterion are written in ADR 0056 before the first score was computed.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import httpx
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import measure_tides as mt  # noqa: E402

from app.prealert.hycom2d import decode_surge, grib_url  # noqa: E402

USER_AGENT = "vigie-api measure_surge_high_water (personal project)"
MODELS = (
    "HYCOM2D-WARP",
    "HYCOM2D-MARP",
)  # forced by ARPEGE: the longest range (ADR 0025: AROME forcing scores the same)
MAX_LEAD_H = 102
CYCLE_HOURS = (0, 6, 12, 18)
# First run still on the public bucket when this measure started (2026-11-29). Only high waters after ADR 0025's last
# observation (2026-11-15 12Z) are scored, so these early runs only feed the long leads.
FIRST_RUN = dt.datetime(2026, 11, 14, 12, 0, tzinfo=dt.UTC)
MAX_SEA_DISTANCE_KM = 15.0  # as ADR 0025


def run_cycles(start: dt.datetime, end_inclusive: dt.datetime) -> list[dt.datetime]:
    out: list[dt.datetime] = []
    cur = start
    while cur <= end_inclusive:
        if cur.hour in CYCLE_HOURS:
            out.append(cur)
        cur += dt.timedelta(hours=6)
    return out


def grib_path(cache_dir: Path, model: str, run: dt.datetime, lead_h: int) -> Path:
    return cache_dir / "hycom_grib2" / model / f"{run:%Y%m%dT%H}Z" / f"{lead_h:03d}.grib2"


def _get_with_retries(client: httpx.Client, url: str) -> Optional[bytes]:
    """The file's bytes, None on 404. Retries a reset connection or a 5xx a few times, then raises."""
    for attempt in range(5):
        try:
            resp = client.get(url, timeout=60.0)
        except (httpx.TransportError, ConnectionResetError):
            time.sleep(2.0 * (attempt + 1))
            continue
        if resp.status_code == 404:
            return None
        if resp.status_code >= 500 or resp.status_code == 429:
            time.sleep(2.0 * (attempt + 1))
            continue
        resp.raise_for_status()
        return resp.content
    raise RuntimeError(f"giving up on {url}")


def fetch(cache_dir: Path, last_run: dt.datetime) -> dict[str, int]:
    """Download every (model, run, lead) still published, keeping the GRIB2 files so the score can be replayed."""
    jobs = [
        (model, run, lead)
        for run in run_cycles(FIRST_RUN, last_run)
        for model in MODELS
        for lead in range(MAX_LEAD_H + 1)
        if not grib_path(cache_dir, model, run, lead).exists()
        and not grib_path(cache_dir, model, run, lead).with_suffix(".missing").exists()
    ]
    counts = {"downloaded": 0, "missing": 0, "already": 0}
    with httpx.Client(headers={"User-Agent": USER_AGENT}, limits=httpx.Limits(max_connections=8)) as client:

        def _one(job: tuple[str, dt.datetime, int]) -> str:
            model, run, lead = job
            path = grib_path(cache_dir, model, run, lead)
            data = _get_with_retries(client, grib_url(model, run, lead))
            path.parent.mkdir(parents=True, exist_ok=True)
            if data is None:
                # Not published (yet): remembered only for runs older than a day, so a late file is tried again.
                if dt.datetime.now(dt.UTC) - run > dt.timedelta(days=1):
                    path.with_suffix(".missing").write_text("", encoding="utf-8")
                return "missing"
            tmp = path.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(path)
            return "downloaded"

        with ThreadPoolExecutor(max_workers=8) as pool:
            for i, status in enumerate(pool.map(_one, jobs), 1):
                counts[status] += 1
                if i % 500 == 0:
                    print(f"{i}/{len(jobs)} {counts}", file=sys.stderr, flush=True)
    return counts


# ------------------------------------------------------------------------------------------------------------------ samples


def _station_list() -> list[Any]:
    import measure_mf_surge as mms  # ADR 0025's 12 gauges, with their basin

    return list(mms.STATIONS)


def sample_run(cache_dir: Path, model: str, run: dt.datetime, stations: list[Any]) -> dict[str, list[Optional[float]]]:
    """The surge (m) of one run at every gauge of its basin, for each lead 0..MAX_LEAD_H (None where no file or no sea cell)."""
    cache = cache_dir / "samples" / model / f"{run:%Y%m%dT%H}Z.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    out: dict[str, list[Optional[float]]] = {bs.station.station_id: [None] * (MAX_LEAD_H + 1) for bs in stations}
    for lead in range(MAX_LEAD_H + 1):
        path = grib_path(cache_dir, model, run, lead)
        if not path.exists():
            continue
        grid = decode_surge(path.read_bytes(), model=model)
        if grid.lead_h != lead or grid.run_utc != run:
            raise ValueError(f"{path} holds run {grid.run_utc} lead {grid.lead_h}")
        for bs in stations:
            hit = grid.sample(bs.station.lat, bs.station.lon, max_distance_km=MAX_SEA_DISTANCE_KM)
            out[bs.station.station_id][lead] = None if hit is None else hit.surge_m
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out), encoding="utf-8")
    return out


# ------------------------------------------------------------------------------------------------------------------- gauges

REFMAR_URL = mt.REFMAR_URL
DATUM_START = dt.datetime(2025, 11, 1, tzinfo=dt.UTC)
DATUM_END = dt.datetime(2026, 11, 1, tzinfo=dt.UTC)
SCORE_START = dt.datetime(2026, 11, 15, 12, 0, tzinfo=dt.UTC)  # ADR 0025's last observation
OBS_SMOOTH_MINUTES = 15
HW_HALF_WINDOW_MIN = 90
HW_SEARCH_HALF_MIN = 180  # a predicted high water is the highest tide within three hours
MIN_COVERAGE = 0.8
EVENT_M = 0.20
LEAD_BINS = ((6, 12), (12, 24), (24, 48), (48, 72), (72, 102))  # the last one includes 102 h
CRITERION_BIN = (24, 48)


def _months(start: dt.datetime, end: dt.datetime) -> list[tuple[dt.datetime, dt.datetime]]:
    out = []
    cur = start
    while cur < end:
        nxt = (cur.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        out.append((cur, min(nxt, end)))
        cur = nxt
    return out


def _refmar(
    station_id: str, source: str, first: dt.datetime, last: dt.datetime, cache_dir: Path
) -> list[tuple[float, float]]:
    params = {"sources": source, "dtStart": f"{first:%Y-%m-%dT%H:%M:%SZ}", "dtEnd": f"{last:%Y-%m-%dT%H:%M:%SZ}"}
    cache = cache_dir / "refmar" / f"{station_id}-s{source}-{first:%Y%m%dT%H%M}-{last:%Y%m%dT%H%M}.json.gz"
    for attempt in range(4):
        try:
            return mt.parse_refmar(mt._get_json(REFMAR_URL.format(station=station_id), params, cache))
        except (httpx.TransportError, ConnectionResetError):
            time.sleep(3.0 * (attempt + 1))
    raise RuntimeError(f"REFMAR {station_id} {first:%Y-%m}: no answer")


def yearly_datum(station: Any, tide_model: Any, cache_dir: Path) -> tuple[float, int, list[str]]:
    """Mean of (measure - tide) over DATUM_START..DATUM_END: hourly validated measures, ten-minute ones for a month without them."""
    from app.services.tides import calibrated_heights, calibration_for

    cell = tide_model.nearest_cell(station.lat, station.lon)
    cal = calibration_for(station.lat, station.lon)
    gaps: list[np.ndarray] = []
    used: list[str] = []
    for first, last in _months(DATUM_START, DATUM_END):
        values = _refmar(station.station_id, "4", first, last, cache_dir)
        src = "4"
        if (
            len(values) < 24 * 10
        ):  # fewer than ten days of hourly validated measures: the ten-minute ones, kept on the hour
            values = [
                (m, v)
                for m, v in _refmar(station.station_id, "2", first, last, cache_dir)
                if abs(m * 24 - round(m * 24)) < 1e-6
            ]
            src = "2"
        if len(values) < 24 * 10:
            used.append(f"{first:%Y-%m}:none")
            continue
        mjd = np.array([m for m, _ in values])
        obs = np.array([v for _, v in values])
        gaps.append(obs - calibrated_heights(tide_model, cell.constants, mjd, cal))
        used.append(f"{first:%Y-%m}:s{src}")
    allgaps = np.concatenate(gaps) if gaps else np.zeros(0)
    allgaps = allgaps[np.isfinite(allgaps)]
    if len(allgaps) == 0:  # no validated measure of the year: no datum, the gauge is left out of the primary scores
        return float("nan"), 0, used
    return float(np.mean(allgaps)), int(len(allgaps)), used


MJD_UNIX_EPOCH = 40587  # MJD of 1970-01-01


def _minute_grid(values: list[tuple[float, float]]) -> tuple[int, np.ndarray]:
    """(MJD, metres) measures on a grid of Unix minutes: (first minute, values, NaN where none)."""
    minutes = np.round((np.array([m for m, _ in values]) - MJD_UNIX_EPOCH) * 1440.0).astype(np.int64)
    first = int(minutes.min())
    grid = np.full(int(minutes.max()) - first + 1, np.nan)
    grid[minutes - first] = [v for _, v in values]
    return first, grid


def _centred_mean(grid: np.ndarray, width: int) -> np.ndarray:
    known = np.isfinite(grid)
    kernel = np.ones(width)
    sums = np.convolve(np.where(known, grid, 0.0), kernel, mode="same")
    counts = np.convolve(known.astype(float), kernel, mode="same")
    return np.where(counts >= (width + 1) // 2, sums / np.maximum(counts, 1.0), np.nan)


@dataclass
class HighWater:
    station_id: str
    minute: int  # minutes since the Unix epoch of the predicted high water
    tide_m: float  # tide alone (no datum) at its highest in the window
    observed_m: float  # highest smoothed measure in the window (chart datum)
    window: np.ndarray  # the tide (no datum) over the window, one value a minute
    window_start: int  # minute of window[0]


def high_waters(station: Any, tide_model: Any, cache_dir: Path, obs_end: dt.datetime) -> tuple[list[HighWater], int]:
    """The predicted high waters after SCORE_START, with the observed height of each (those with enough measures)."""
    from app.services.tides import calibrated_heights, calibration_for, mjd_from_unix

    start = SCORE_START - dt.timedelta(hours=4)
    raw = _refmar(station.station_id, "1", start, obs_end, cache_dir)
    first_min, grid = _minute_grid(raw)
    smooth = _centred_mean(grid, OBS_SMOOTH_MINUTES)
    last_measure_min = first_min + int(np.max(np.nonzero(np.isfinite(grid))[0]))

    t0 = int(SCORE_START.timestamp() // 60)
    t1 = last_measure_min - 120
    minutes = np.arange(t0 - HW_SEARCH_HALF_MIN, t1 + HW_SEARCH_HALF_MIN + 1)
    cell = tide_model.nearest_cell(station.lat, station.lon)
    tide = calibrated_heights(
        tide_model,
        cell.constants,
        np.array([mjd_from_unix(m * 60.0) for m in minutes]),
        calibration_for(station.lat, station.lon),
    )

    out: list[HighWater] = []
    skipped = 0
    for k in range(HW_SEARCH_HALF_MIN, len(minutes) - HW_SEARCH_HALF_MIN):
        lo, hi = k - HW_SEARCH_HALF_MIN, k + HW_SEARCH_HALF_MIN + 1
        if tide[k] < tide[lo:hi].max() or (k > 0 and tide[k] == tide[k - 1]):
            continue
        m = int(minutes[k])
        if not t0 < m <= t1:
            continue
        w0, w1 = m - HW_HALF_WINDOW_MIN, m + HW_HALF_WINDOW_MIN
        idx = np.arange(w0, w1 + 1) - first_min
        if idx[0] < 0 or idx[-1] >= len(smooth):
            skipped += 1
            continue
        obs_w = smooth[idx]
        if np.mean(np.isfinite(obs_w)) < MIN_COVERAGE:
            skipped += 1
            continue
        tide_w = tide[k - HW_HALF_WINDOW_MIN : k + HW_HALF_WINDOW_MIN + 1]
        out.append(HighWater(station.station_id, m, float(tide[k]), float(np.nanmax(obs_w)), tide_w.copy(), w0))
    return out, skipped


# -------------------------------------------------------------------------------------------------------------------- score


def _surge_on_window(series: list[Optional[float]], run: dt.datetime, w_start: int, n: int) -> Optional[np.ndarray]:
    """The run's surge interpolated linearly to each minute of the window; None if an hour it needs is missing."""
    run_min = int(run.timestamp() // 60)
    rel_h = (np.arange(w_start, w_start + n) - run_min) / 60.0
    lo = int(math.floor(rel_h[0]))
    hi = int(math.ceil(rel_h[-1]))
    if lo < 0 or hi > MAX_LEAD_H:
        return None
    hours = list(range(lo, hi + 1))
    vals = [series[h] for h in hours]
    if any(v is None for v in vals):
        return None
    return np.interp(rel_h, np.array(hours, dtype=float), np.array(vals, dtype=float))


def _bin_of(lead_h: float) -> Optional[tuple[int, int]]:
    for b in LEAD_BINS:
        if b[0] <= lead_h < b[1] or (b == LEAD_BINS[-1] and lead_h == b[1]):
            return b
    return None


def _stats(err: list[float]) -> dict[str, Any]:
    a = np.array(err)
    if len(a) == 0:
        return {"n": 0}
    return {
        "n": int(len(a)),
        "mae_cm": float(np.mean(np.abs(a)) * 100),
        "rms_cm": float(np.sqrt(np.mean(a**2)) * 100),
        "bias_cm": float(np.mean(a) * 100),
    }


def _events(obs_skew: list[float], fc_skew: list[float]) -> dict[str, Any]:
    obs, fc = np.array(obs_skew), np.array(fc_skew)
    o = obs >= EVENT_M
    f = fc >= EVENT_M
    hits, misses, false = int(np.sum(o & f)), int(np.sum(o & ~f)), int(np.sum(~o & f))
    return {
        "observed_pairs": int(np.sum(o)),
        "hits": hits,
        "misses": misses,
        "false_alarms": false,
        "pod": hits / (hits + misses) if hits + misses else None,
        "far": false / (hits + false) if hits + false else None,
        # Diagnostic, not in the criterion: how far the forecast skew surge falls from the observed one on the observed events.
        "event_bias_cm": float(np.mean(fc[o] - obs[o]) * 100) if o.any() else None,
    }


def score(cache_dir: Path, obs_end: dt.datetime) -> dict[str, Any]:
    from app.services.tides import TideModel

    tide_model = TideModel()
    frozen = {
        s["id"]: s
        for s in json.loads(
            gzip.decompress((REPO_ROOT / "docs" / "measurements" / "mf-surge-2026-11-results.json.gz").read_bytes())
        )["stations"]
    }
    stations = _station_list()
    runs = run_cycles(FIRST_RUN, obs_end)
    samples: dict[str, dict[dt.datetime, dict[str, list[Optional[float]]]]] = {}
    for model in MODELS:
        basin = [bs for bs in stations if bs.model_for("arpege") == model]
        samples[model] = {run: sample_run(cache_dir, model, run, basin) for run in runs}
        print(f"sampled {model}", file=sys.stderr, flush=True)

    predictors = ("tide_year", "hycom_year", "tide_adr0025", "hycom_adr0025")
    per_station: list[dict[str, Any]] = []
    pooled: dict[str, dict[str, Any]] = {}  # basin -> bin -> predictor -> errors
    for bs in stations:
        st = bs.station
        sid = st.station_id
        model = bs.model_for("arpege")
        datum, datum_n, datum_months = yearly_datum(st, tide_model, cache_dir)
        offset25 = float(frozen[sid]["offset_eot20_m"])
        bias25 = float(frozen[sid]["train_bias_arpege_cm"]) / 100.0
        hws, skipped = high_waters(st, tide_model, cache_dir, obs_end)
        errs: dict[str, dict[str, list[float]]] = {f"{b[0]}-{b[1]}": {p: [] for p in predictors} for b in LEAD_BINS}
        skews: dict[str, tuple[list[float], list[float]]] = {f"{b[0]}-{b[1]}": ([], []) for b in LEAD_BINS}
        distinct: dict[str, set[int]] = {f"{b[0]}-{b[1]}": set() for b in LEAD_BINS}
        obs_skews_all: list[float] = []
        for hw in hws:
            tide_hw_year = hw.tide_m + datum
            obs_skew = hw.observed_m - tide_hw_year
            has_datum = math.isfinite(datum)
            if has_datum:
                obs_skews_all.append(obs_skew)
            for run in runs:
                lead = (hw.minute - run.timestamp() / 60.0) / 60.0
                b = _bin_of(lead)
                if b is None:
                    continue
                surge = _surge_on_window(samples[model][run][sid], run, hw.window_start, len(hw.window))
                if surge is None:
                    continue
                key = f"{b[0]}-{b[1]}"
                fc_year = float(np.max(hw.window + datum + surge))
                if has_datum:
                    errs[key]["tide_year"].append(tide_hw_year - hw.observed_m)
                    errs[key]["hycom_year"].append(fc_year - hw.observed_m)
                errs[key]["tide_adr0025"].append(hw.tide_m + offset25 - hw.observed_m)
                errs[key]["hycom_adr0025"].append(float(np.max(hw.window + offset25 + surge - bias25)) - hw.observed_m)
                if has_datum:
                    skews[key][0].append(obs_skew)
                    skews[key][1].append(fc_year - tide_hw_year)
                if has_datum:
                    distinct[key].add(hw.minute)
        leads_out = {}
        for key in errs:
            leads_out[key] = {p: _stats(errs[key][p]) for p in predictors}
            leads_out[key]["distinct_high_waters"] = len(distinct[key])
            leads_out[key]["events_hycom_year"] = _events(*skews[key])
            basin_pool = pooled.setdefault(bs.basin, {}).setdefault(
                key, {p: [] for p in predictors} | {"obs_skew": [], "fc_skew": [], "distinct": set()}
            )
            for p in predictors:
                basin_pool[p].extend(errs[key][p])
            basin_pool["obs_skew"].extend(skews[key][0])
            basin_pool["fc_skew"].extend(skews[key][1])
            basin_pool["distinct"].update((sid, m) for m in distinct[key])
        obs_arr = np.array(obs_skews_all)
        per_station.append({
            "id": sid, "station": st.name, "basin": bs.basin,
            "datum_year_m": datum, "datum_hours": datum_n, "datum_months": datum_months,
            "offset_adr0025_m": offset25, "bias_adr0025_cm": bias25 * 100,
            "high_waters": len(hws), "high_waters_skipped": skipped,
            "observed_skew_max_cm": float(np.max(obs_arr) * 100) if len(obs_arr) else None,
            "observed_skew_mean_cm": float(np.mean(obs_arr) * 100) if len(obs_arr) else None,
            "observed_events": int(np.sum(obs_arr >= EVENT_M)),
            "leads": leads_out,
        })  # fmt: skip
        print(f"scored {st.name}: {len(hws)} high waters", file=sys.stderr, flush=True)

    pooled_out: dict[str, Any] = {}
    for basin, bins in pooled.items():
        pooled_out[basin] = {}
        for key, d in bins.items():
            pooled_out[basin][key] = {p: _stats(d[p]) for p in predictors} | {
                "distinct_high_waters": len(d["distinct"]),
                "events_hycom_year": _events(d["obs_skew"], d["fc_skew"]),
            }
    distinct_events = {
        basin: sum(s["observed_events"] for s in per_station if s["basin"] == basin) for basin in ("ATL", "MED")
    }
    return {
        "first_run": FIRST_RUN.isoformat(), "last_run": runs[-1].isoformat(), "runs": len(runs),
        "score_start": SCORE_START.isoformat(), "obs_end": obs_end.isoformat(),
        "datum_window": [DATUM_START.isoformat(), DATUM_END.isoformat()],
        "stations": per_station, "pooled": pooled_out, "distinct_observed_events": distinct_events,
    }  # fmt: skip


def criterion(results: dict[str, Any]) -> dict[str, Any]:
    """ADR 0056's criterion, applied as written before the first score."""
    key = f"{CRITERION_BIN[0]}-{CRITERION_BIN[1]}"
    atl = results["pooled"]["ATL"]
    gain = 1.0 - atl[key]["hycom_year"]["mae_cm"] / atl[key]["tide_year"]["mae_cm"]
    kept = [
        s["station"]
        for s in results["stations"]
        if s["basin"] == "ATL"
        and s["leads"][key]["tide_year"].get("n")
        and s["leads"][key]["hycom_year"]["mae_cm"] < s["leads"][key]["tide_year"]["mae_cm"]
    ]
    no_datum = [s["station"] for s in results["stations"] if s["basin"] == "ATL" and not s["datum_hours"]]
    gain_by_bin = {
        f"{b[0]}-{b[1]}": 1.0
        - atl[f"{b[0]}-{b[1]}"]["hycom_year"]["mae_cm"] / atl[f"{b[0]}-{b[1]}"]["tide_year"]["mae_cm"]
        for b in LEAD_BINS
        if atl.get(f"{b[0]}-{b[1]}", {}).get("tide_year", {}).get("n")
    }
    dropped = [s["station"] for s in results["stations"] if s["basin"] == "ATL" and s["station"] not in kept]
    n_events = results["distinct_observed_events"]["ATL"]
    ev = atl[key]["events_hycom_year"]
    events_ok: Optional[bool] = None
    if n_events >= 15:
        events_ok = ev["pod"] is not None and ev["far"] is not None and ev["pod"] >= 0.6 and ev["far"] <= 0.4
    horizon = None
    for b in LEAD_BINS:
        k = f"{b[0]}-{b[1]}"
        if (
            k in atl
            and atl[k]["tide_year"].get("n")
            and 1.0 - atl[k]["hycom_year"]["mae_cm"] / atl[k]["tide_year"]["mae_cm"] >= 0.25
        ):
            horizon = k
        else:
            break
    return {
        "gain_24_48": gain, "gain_ok": gain >= 0.25, "gain_by_bin": gain_by_bin, "no_datum": no_datum,
        "kept": kept, "dropped": dropped, "gauges_ok": len(kept) >= 8,
        "distinct_events": n_events, "events_ok": events_ok, "horizon": horizon,
        "retained": gain >= 0.25 and len(kept) >= 8 and events_ok is not False,
    }  # fmt: skip


def format_markdown(results: dict[str, Any], crit: dict[str, Any]) -> str:
    def row(name: str, d: dict[str, Any]) -> str:
        return (
            f"| {name} | {d['n']} | {d['mae_cm']:.1f} | {d['rms_cm']:.1f} | {d['bias_cm']:+.1f} |"
            if d.get("n")
            else f"| {name} | 0 | | | |"
        )

    lines = [
        "# Measure: Météo-France HYCOM2D storm surge at high water vs SHOM REFMAR gauges (2026-11)",
        "",
        "Measured with [`tools/measure_surge_high_water.py`](../../tools/measure_surge_high_water.py) (raw figures: `surge-high-water-2026-11-results.json.gz`), "
        "for [ADR 0056](../decisions/0056-storm-surge-at-high-water-measured-against-gauges.md), whose protocol and criterion were committed before this was computed.",
        "",
        f"**Setup.** {results['runs']} runs of `HYCOM2D-WARP` (11 Atlantic and Channel gauges) and `HYCOM2D-MARP` (Marseille), "
        f"{results['first_run'][:13]}Z to {results['last_run'][:13]}Z, leads 0 to 102 h, from Météo-France's public bucket. "
        f"High waters scored from {results['score_start'][:16]}Z (after ADR 0025's last observation) to two hours before the newest REFMAR measure "
        f"({results['obs_end'][:16]}Z asked). Error = forecast height of the high water − observed (REFMAR, 15-minute centred mean, highest within 90 min). "
        "`tide (year)`: EOT20 + each gauge's mean (measure − tide) over 2025-11-01..2026-11-01; `surge (year)`: the same + the raw model surge. "
        "`tide (0025)` / `surge (0025)`: ADR 0025's offset and bias, fitted on 2026-11-01..08, frozen.",
        "",
        "## Criterion (ADR 0056)",
        "",
        f"- Pooled mean absolute error at 24–48 h, Atlantic and Channel: {100 * crit['gain_24_48']:.0f} % lower than the tide alone (needs ≥ 25 %): **{'met' if crit['gain_ok'] else 'not met'}**.",
        f"- Gauges where the surge does better at 24–48 h: {len(crit['kept'])} of 11 (needs ≥ 8): **{'met' if crit['gauges_ok'] else 'not met'}**"
        + (f"; not better: {', '.join(crit['dropped'])}" if crit["dropped"] else "")
        + (
            f" (without a validated measure of the year, so without a datum: {', '.join(crit['no_datum'])})."
            if crit["no_datum"]
            else "."
        ),
        "- Pooled gain of the mean absolute error by lead: "
        + ", ".join(f"{k} h {100 * g:.0f} %" for k, g in crit["gain_by_bin"].items())
        + ".",
        f"- Distinct observed high waters of +20 cm or more: {crit['distinct_events']}; "
        + (
            "fewer than 15, the warning side is **not measured**."
            if crit["events_ok"] is None
            else f"POD/FAR condition **{'met' if crit['events_ok'] else 'not met'}**."
        ),
        f"- Longest lead bin still ≥ 25 % better: **{(crit['horizon'] + ' h') if crit['horizon'] else 'none'}**.",
        f"- **Retained: {'yes' if crit['retained'] else 'no'}.**",
        "",
    ]
    for basin, title in (
        ("ATL", "Atlantic and Channel (pooled pairs; the year-datum rows have no Lorient)"),
        ("MED", "Marseille"),
    ):
        lines += [f"## {title}", ""]
        for key, d in results["pooled"][basin].items():
            ev = d["events_hycom_year"]
            pod = "–" if ev["pod"] is None else f"{ev['pod']:.2f}"
            far = "–" if ev["far"] is None else f"{ev['far']:.2f}"
            lines += [
                f"**Lead {key} h** — {d['distinct_high_waters']} distinct high waters; events (+20 cm) for `surge (year)`: "
                f"{ev['observed_pairs']} observed pairs, {ev['hits']} hits, {ev['misses']} misses, {ev['false_alarms']} false alarms (POD {pod}, FAR {far})"
                + (
                    "."
                    if ev["event_bias_cm"] is None
                    else f"; on the observed events the forecast skew surge is {ev['event_bias_cm']:+.1f} cm off on average."
                ),
                "",
                "| Predictor | pairs | MAE cm | RMS cm | bias cm |",
                "| --- | ---: | ---: | ---: | ---: |",
                row("tide alone (year datum)", d["tide_year"]),
                row("tide + surge (year datum)", d["hycom_year"]),
                row("tide alone (ADR 0025 offset)", d["tide_adr0025"]),
                row("tide + surge (ADR 0025 calibration)", d["hycom_adr0025"]),
                "",
            ]
    key = f"{CRITERION_BIN[0]}-{CRITERION_BIN[1]}"
    lines += [
        f"## Per gauge at {key} h (MAE cm of the high-water height)",
        "",
        "| Gauge | high waters | max observed skew surge cm | events +20 cm | tide (year) | surge (year) | tide (0025) | surge (0025) | year datum − ADR 0025 offset cm |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in results["stations"]:
        e = s["leads"][key]
        cells = " | ".join(
            f"{e[p]['mae_cm']:.1f}" if e[p].get("n") else ""
            for p in ("tide_year", "hycom_year", "tide_adr0025", "hycom_adr0025")
        )
        lines.append(
            f"| {s['station']} | {s['high_waters']} | "
            + ("" if s["observed_skew_max_cm"] is None else f"{s['observed_skew_max_cm']:+.0f}")
            + f" | {s['observed_events'] if s['datum_hours'] else ''} | {cells} | "
            + ("no datum" if not s["datum_hours"] else f"{100 * (s['datum_year_m'] - s['offset_adr0025_m']):+.1f}")
            + " |"
        )
    lines += [
        "",
        "## Attribution",
        "",
        "- REFMAR tide gauge observations: SHOM (Licence Ouverte Etalab 2.0).",
        "- HYCOM2D storm surge (`HYCOM2D-WARP`, `HYCOM2D-MARP`): Météo-France (Licence Ouverte Etalab 2.0, public bucket `meteofrance-pnt`).",
        "- Astronomical tide: EOT20 (Hart-Davis et al. 2021, CC BY 4.0) with ADR 0019's calibration.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p_fetch = sub.add_parser("fetch", help="Download the HYCOM2D runs still published on the public bucket.")
    p_fetch.add_argument("--cache-dir", type=Path, required=True, help="Local cache directory outside the repo.")
    p_fetch.add_argument(
        "--last-run", help="Last run to fetch, YYYY-MM-DDTHH (UTC); default: the latest 6-hourly cycle."
    )
    p_score = sub.add_parser("score", help="Score the downloaded runs against the gauges.")
    p_score.add_argument("--cache-dir", type=Path, required=True, help="Local cache directory outside the repo.")
    p_score.add_argument(
        "--obs-end", help="Last minute of REFMAR measures asked, YYYY-MM-DDTHH:MM (UTC); default: now."
    )
    p_score.add_argument(
        "--write", action="store_true", help="Write docs/measurements/surge-high-water-2026-11.md and its JSON.gz."
    )
    args = parser.parse_args()

    if args.command == "fetch":
        if args.last_run:
            last = dt.datetime.strptime(args.last_run, "%Y-%m-%dT%H").replace(tzinfo=dt.UTC)
        else:
            now = dt.datetime.now(dt.UTC)
            last = now.replace(hour=now.hour - now.hour % 6, minute=0, second=0, microsecond=0)
        print(fetch(args.cache_dir, last))
        return 0
    if args.obs_end:
        obs_end = dt.datetime.strptime(args.obs_end, "%Y-%m-%dT%H:%M").replace(tzinfo=dt.UTC)
    else:
        obs_end = dt.datetime.now(dt.UTC).replace(second=0, microsecond=0)
    results = score(args.cache_dir, obs_end)
    crit = criterion(results)
    results["criterion"] = crit
    report = format_markdown(results, crit)
    print(report)
    if args.write:
        out_dir = REPO_ROOT / "docs" / "measurements"
        (out_dir / "surge-high-water-2026-11.md").write_text(report, encoding="utf-8", newline="\n")
        payload = json.dumps(results, indent=1, default=str).encode("utf-8")
        (out_dir / "surge-high-water-2026-11-results.json.gz").write_bytes(gzip.compress(payload, mtime=0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
