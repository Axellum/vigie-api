"""Compare Vigie's local circumstances of solar eclipses with the IMCCE's (OPALE), place by place.

The IMCCE (Paris Observatory) computes the circumstances of an eclipse for a place with its own ephemeris (INPOP) and gives them in
UTC to the whole second: ``https://opale.imcce.fr/api/v1/phenomena/eclipses/10/<date>?observer=<lat>,<lon>``. This tool asks it for
each case of ``CASES`` (one request a second; ``--cache DIR`` keeps the answers and reads them back) and prints, for each contact,
Vigie's time minus the IMCCE's, and the durations of the partial and central phases (which the IMCCE gives to the tenth of a second).
``--nasa`` computes Vigie's side as before ADR 0061 (NASA's delta-T, and TT - delta-T as the clock's time).

    python tools/check_eclipses_imcce.py --cache DIR [--nasa] [--markdown]

The measure of 2026-11-29 is ``docs/measurements/eclipse-imcce.md``.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import eclipse_besselian as eb  # noqa: E402

URL = "https://opale.imcce.fr/api/v1/phenomena/eclipses/10/{date}"
USER_AGENT = "vigie-api check_eclipses_imcce (personal project)"
CASES = [
    ("2024-04-08", "Dallas", 32.78, -96.80),
    ("2024-04-08", "Montreal", 45.50, -73.57),
    ("2026-08-12", "Burgos", 42.34, -3.70),
    ("2026-08-12", "Valencia", 39.47, -0.38),
    ("2026-08-12", "Reykjavik", 64.15, -21.94),
    ("2026-08-12", "Paris", 48.86, 2.35),
    ("2026-08-12", "Marseille", 43.30, 5.37),
    ("2027-08-02", "Cadiz", 36.53, -6.29),
    ("2027-08-02", "Tangier", 35.77, -5.80),
    ("2027-08-02", "Luxor", 25.69, 32.64),
    ("2027-08-02", "Paris", 48.86, 2.35),
    ("2028-01-26", "Lisbon", 38.72, -9.14),
    ("2028-07-22", "Sydney", -33.87, 151.21),
    ("2028-07-22", "Melbourne", -37.81, 144.96),
    ("2029-01-14", "Chicago", 41.88, -87.63),
    ("2030-06-01", "Athens", 37.98, 23.73),
    ("2030-06-01", "Istanbul", 41.01, 28.98),
    ("2030-11-25", "Cape Town", -33.92, 18.42),
    ("2031-05-21", "Chennai", 13.08, 80.27),
    ("2033-03-30", "Anchorage", 61.22, -149.90),
    ("2035-09-02", "Tokyo", 35.68, 139.69),
    ("2045-08-12", "Miami", 25.76, -80.19),
]
NAMES = {"P1": "partial_begin", "U1": "central_begin", "greatest": "maximum", "U4": "central_end", "P4": "partial_end"}


def opale(date: str, lat: float, lon: float, cache: Optional[Path]) -> Optional[dict[str, Any]]:
    path = None if cache is None else cache / f"{date}_{lat}_{lon}.json"
    if path is not None and path.exists():
        body = json.loads(path.read_text(encoding="utf-8"))
    else:
        response = httpx.get(URL.format(date=date), params={"observer": f"{lat},{lon}"}, headers={"User-Agent": USER_AGENT}, timeout=60)
        response.raise_for_status()
        body = response.json()
        if path is not None:
            path.write_text(json.dumps(body), encoding="utf-8")
        time.sleep(1.0)
    data = body["response"]["data"]
    return data[0] if data else None


def seconds(text: str) -> float:
    h, m, s = text.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def utc(text: str) -> float:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp()


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Compare Vigie's eclipse contacts with the IMCCE's.")
    parser.add_argument("--cache", type=Path, help="keep the IMCCE's answers in this folder and read them back")
    parser.add_argument("--nasa", action="store_true", help="Vigie as before ADR 0061 (NASA's delta-T, UT1 as the clock)")
    parser.add_argument("--markdown", action="store_true")
    args = parser.parse_args(argv)
    if args.cache is not None:
        args.cache.mkdir(parents=True, exist_ok=True)
    head = "| Eclipse | Place | delta-T used / IMCCE (s) | P1 | max | P4 | C2 | C3 | partial phase | central phase (IMCCE) |"
    print(head if args.markdown else head.replace("|", " "))
    if args.markdown:
        print("|" + " --- |" * 10)
    for date, name, lat, lon in CASES:
        theirs = opale(date, lat, lon, args.cache)
        eclipse = eb.eclipse_on(date)
        if theirs is None or eclipse is None:
            continue
        if args.nasa:
            eclipse = eclipse.with_nasa_delta_t()
        local = eb.local_circumstances(eclipse, lat, lon)
        ours = {c.name: c.time_utc for c in local.contacts}
        gap = {k: ours[NAMES[k]] - utc(e["date"]) for k, e in theirs["events"].items() if NAMES.get(k) in ours}
        partial = theirs["duration"]["penumbral"]
        central = theirs["duration"]["umbral"]
        d_partial = (
            ours["partial_end"] - ours["partial_begin"] - seconds(partial) if partial and {"partial_begin", "partial_end"} <= set(ours) else None
        )
        d_central = local.central_duration_s - seconds(central) if central and local.central_duration_s else None

        def cell(value: Optional[float]) -> str:
            return "" if value is None else f"{value:+.1f}"

        their_dt = -theirs["events"]["P1"]["UT1-TT"]
        cells = [
            date,
            name,
            f"{eclipse.delta_t_s:.2f} / {their_dt:.2f}",
            cell(gap.get("P1")),
            cell(gap.get("greatest")),
            cell(gap.get("P4")),
            cell(gap.get("U1")),
            cell(gap.get("U4")),
            cell(d_partial),
            f"{cell(d_central)} ({central})" if central else "",
        ]
        print(("| " + " | ".join(cells) + " |") if args.markdown else "  ".join(cells))
    return 0


if __name__ == "__main__":
    sys.exit(main())
