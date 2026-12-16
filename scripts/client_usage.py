"""Read the anonymous count of the clients of this instance (ADR 0085): who asks the API, a day, by family of client.

    python scripts/client_usage.py                 # the last 14 days, from VIGIE_DB_PATH or vigie.db
    python scripts/client_usage.py --days 30
    python scripts/client_usage.py --db /data/vigie.db

Only counts are stored: for a day and a family (the first word of a User-Agent), how many different callers and how many reads.
A caller is an address, not a person: several clients behind one home count once, a phone that changes address counts twice.
Where the server restarted in a day, the callers are the largest count of that day's runs (a lower bound).
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.client_usage import read_usage  # noqa: E402
from app.services.storage_wal import default_db_path  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--days", type=int, default=14, help="how many days back (default 14)")
    parser.add_argument("--db", type=Path, default=None, help="the database (default: VIGIE_DB_PATH, else vigie.db)")
    args = parser.parse_args(argv)
    db = args.db or default_db_path()
    try:
        rows = read_usage(db, days=args.days)
    except Exception as error:  # a missing database or table: the count was never turned on here
        print(f"Nothing to read in {db}: {error}. Is VIGIE_CLIENT_COUNT=1 set on this instance?", file=sys.stderr)
        return 1
    if not rows:
        print(f"No count in the last {args.days} days ({db}).")
        return 0
    print(f"{'day (UTC)':<11}{'family':<26}{'callers':>8}{'reads':>9}  note")
    per_family: dict[str, list[int]] = defaultdict(list)
    for row in rows:
        note = f"{row['runs']} runs: lower bound" if int(row["runs"]) > 1 else ""  # type: ignore[call-overload]
        print(f"{row['day']:<11}{row['family']:<26}{row['callers']:>8}{row['reads']:>9}  {note}")
        per_family[str(row["family"])].append(int(row["callers"]))  # type: ignore[call-overload]
    print()
    print("Per family, over the days read (callers a day: average, largest):")
    for family, counts in sorted(per_family.items(), key=lambda item: -max(item[1])):
        print(f"  {family:<26}{sum(counts) / len(counts):>7.1f}{max(counts):>7}   ({len(counts)} days)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
