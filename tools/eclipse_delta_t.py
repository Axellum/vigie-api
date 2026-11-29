"""Write ``app/data/eclipse-delta-t.json``: the delta-T Vigie uses for each eclipse of NASA's catalogue (ADR 0061).

NASA's elements are in Terrestrial Time; a time on a clock (UT) is TT minus delta-T, and the Earth's turn at a given TT depends on it
too. NASA's pages carry a delta-T extrapolated when they were made (71.4 s for 2026-08-12, 71.7 s for 2027-08-02), but the Earth
turned faster than foreseen: the IERS measured 69.17 s on 2026-08-12. Every contact of a place came out 2 to 5 s early
(``docs/measurements/eclipse-imcce.md``). This tool takes delta-T from the Earth orientation data of the IERS instead:

- **measured**: an eclipse up to the last day the IERS measured (flag ``I`` of ``finals2000A.all``), delta-T on that day, interpolated
  to the instant of greatest eclipse;
- **predicted**: up to the last day the IERS predicts (flag ``P``, about a year ahead, Bulletin A), the prediction;
- **extrapolated**: further ahead, the last predicted value carried along the long-term parabola of Stephenson, Morrison and
  Hohenkerk (2016, Proc. R. Soc. A 472: 20160404, equation 4.1: delta-T = -320.0 + 32.5 u^2 s, u = (year - 1825) / 100). The
  parabola is their fit of 2,700 years, not a forecast: the decade-long swings of the Earth's rotation (a few seconds) are not in it,
  and the value is a conjecture that grows less sure with the years.

delta-T = 32.184 s + (TAI - UTC) - (UT1 - UTC). TAI - UTC is the count of leap seconds below; the tool fails if UT1 - UTC jumps by
about a second after the last one (a new leap second: add it to ``LEAP_SECONDS``).

delta-T only says how far the Earth has turned (where the shadow falls). The time a clock shows is UTC: each eclipse also gets
``tt_minus_utc_s`` = 32.184 s + TAI - UTC, with the leap seconds known on the day the file is written, and none after (none is
announced in Bulletin C 72 of July 2026, and the CGPM decided in 2022 that the largest UT1 - UTC allowed "will be increased in, or
before, 2035"). Taking TT - delta-T as the clock's time (UT1, as NASA's pages
do) is right to 0.9 s while leap seconds are added, but drifts from UTC once they are not: about 11 s by 2035, 25 s by 2045 with the
parabola. The IMCCE gives its times in UTC the same way.

    python tools/eclipse_delta_t.py                  # download finals2000A.all from the IERS and write the file
    python tools/eclipse_delta_t.py --finals FILE    # from a copy
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from bisect import bisect_right
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Optional

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
CATALOGUE = REPO_ROOT / "app" / "data" / "solar-eclipses.json.gz"
OUTPUT = REPO_ROOT / "app" / "data" / "eclipse-delta-t.json"
FINALS_URL = "https://datacenter.iers.org/data/9/finals2000A.all"
USER_AGENT = "vigie-api eclipse_delta_t (personal project)"
TT_MINUS_TAI = 32.184
# TAI - UTC from the given day (IERS Bulletin C, https://hpiers.obspm.fr/iers/bul/bulc/Leap_Second.dat); the catalogue starts in 2001.
LEAP_SECONDS = (
    ("1999-01-01", 32.0),
    ("2006-01-01", 33.0),
    ("2009-01-01", 34.0),
    ("2012-07-01", 35.0),
    ("2015-07-01", 36.0),
    ("2017-01-01", 37.0),
)
FIRST_DAY = "2000-01-01"  # the catalogue starts in 2001
# The long-term parabola (Stephenson, Morrison and Hohenkerk 2016, equation 4.1).
PARABOLA_C = 32.5
PARABOLA_YEAR = 1825.0


def tai_minus_utc(day: str) -> float:
    days = [d for d, _ in LEAP_SECONDS]
    index = bisect_right(days, day) - 1
    if index < 0:
        raise ValueError(f"{day} is before the first leap second of the table")
    return LEAP_SECONDS[index][1]


def read_finals(text: str) -> list[tuple[float, str, float]]:
    """``(mjd, flag, delta_t)`` for each day of ``finals2000A.all`` with a UT1 - UTC (flag ``I`` measured, ``P`` predicted)."""
    rows: list[tuple[float, str, float]] = []
    previous: Optional[tuple[str, float]] = None
    for line in text.splitlines():
        if len(line) < 68 or not line[58:68].strip() or line[57] not in "IP":
            continue
        yy = int(line[0:2])
        day = f"{yy + (1900 if yy >= 73 else 2000):04d}-{int(line[2:4]):02d}-{int(line[4:6]):02d}"
        if day < FIRST_DAY:
            continue
        ut1_utc = float(line[58:68])
        if previous is not None and day > LEAP_SECONDS[-1][0] and abs(ut1_utc - previous[1]) > 0.5:
            raise ValueError(f"UT1 - UTC jumps on {day}: a leap second after {LEAP_SECONDS[-1][0]}? Add it to LEAP_SECONDS")
        previous = (day, ut1_utc)
        rows.append((float(line[7:15]), line[57], TT_MINUS_TAI + tai_minus_utc(day) - ut1_utc))
    if not rows:
        raise ValueError("no Earth orientation row read")
    return rows


def mjd_of(instant: datetime) -> float:
    return (instant - datetime(1858, 11, 17, tzinfo=timezone.utc)).total_seconds() / 86400.0


def decimal_year(mjd: float) -> float:
    return 2000.0 + (mjd - 51544.5) / 365.25


def parabola(year: float) -> float:
    u = (year - PARABOLA_YEAR) / 100.0
    return -320.0 + PARABOLA_C * u * u


def delta_t_at(rows: list[tuple[float, str, float]], mjd: float) -> tuple[float, str]:
    """delta-T at ``mjd`` (UT) and its basis: measured, predicted or extrapolated."""
    last_mjd, _, last_value = rows[-1]
    if mjd > last_mjd:
        return last_value + parabola(decimal_year(mjd)) - parabola(decimal_year(last_mjd)), "extrapolated"
    mjds = [r[0] for r in rows]
    i = max(1, bisect_right(mjds, mjd))
    (m0, f0, v0), (m1, f1, v1) = rows[i - 1], rows[i]
    value = v0 + (v1 - v0) * (mjd - m0) / (m1 - m0)
    return value, ("measured" if f0 == "I" and f1 == "I" else "predicted")


def build(finals_text: str, read_on: str) -> dict[str, Any]:
    rows = read_finals(finals_text)
    with gzip.open(CATALOGUE, "rt", encoding="utf-8") as handle:
        eclipses = json.load(handle)["eclipses"]
    out: dict[str, Any] = {}
    for e in eclipses:
        midnight = datetime.fromisoformat(e["date"]).replace(tzinfo=timezone.utc)
        greatest = mjd_of(midnight) + e["greatest_ut_s"] / 86400.0
        value, basis = delta_t_at(rows, greatest)
        out[e["date"]] = {
            "delta_t_s": round(value, 2),
            "basis": basis,
            "tt_minus_utc_s": round(TT_MINUS_TAI + tai_minus_utc(e["date"]), 3),
        }
    measured = [r for r in rows if r[1] == "I"]
    return {
        "source": FINALS_URL,
        "read_on": read_on,
        "last_measured_day": _day(measured[-1][0]) if measured else None,
        "last_predicted_day": _day(rows[-1][0]),
        "extrapolation": "Stephenson, Morrison and Hohenkerk 2016 (Proc. R. Soc. A 472: 20160404), equation 4.1, from the last predicted day",
        "eclipses": out,
    }


def _day(mjd: float) -> str:
    return date.fromordinal(date(1858, 11, 17).toordinal() + int(mjd)).isoformat()


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Write the delta-T of each eclipse from the IERS Earth orientation data.")
    parser.add_argument("--finals", type=Path, help="a copy of finals2000A.all instead of the download")
    args = parser.parse_args(argv)
    if args.finals is not None:
        text = args.finals.read_text(encoding="utf-8")
    else:
        response = httpx.get(FINALS_URL, headers={"User-Agent": USER_AGENT}, timeout=60, follow_redirects=True)
        response.raise_for_status()
        text = response.text
    built = build(text, date.today().isoformat())
    OUTPUT.write_text(json.dumps(built, indent=1, sort_keys=False) + "\n", encoding="utf-8", newline="\n")
    counts: dict[str, int] = {}
    for item in built["eclipses"].values():
        counts[item["basis"]] = counts.get(item["basis"], 0) + 1
    print(f"{OUTPUT.relative_to(REPO_ROOT)}: {len(built['eclipses'])} eclipses, {counts}, measured to {built['last_measured_day']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
