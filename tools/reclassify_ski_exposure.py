"""Re-derive ``exposure_cardinal`` and ``exposure_class`` of the bundled ski pistes from their stored fields.

Offline and deterministic: reads ``app/data/ski-pistes/*.json.gz``, applies ``build_ski_pistes.exposure_of`` to each
stretch's ``terrain_aspect_deg`` and ``avg_slope_deg``, rewrites the files the same way the builder does and updates the
sizes in ``index.json``. No OSM or IGN request (ADR 0109, amendment of 2026-12-22).

    python tools/reclassify_ski_exposure.py [--out-dir app/data/ski-pistes]
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.build_ski_pistes import DEFAULT_OUT_DIR, reclassify_exposure, write_gz  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args(argv)
    index_path = args.out_dir / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    total = 0
    for row in index["areas"]:
        path = args.out_dir / f"{row['id']}.json.gz"
        with gzip.open(path, "rb") as handle:
            dataset = json.loads(handle.read().decode("utf-8"))
        changed = reclassify_exposure(dataset)
        row["gzip_bytes"] = write_gz(path, dataset)
        total += row["gzip_bytes"]
        print(f"{row['id']}: {changed} of {len(dataset['pistes'])} stretches changed")
    index["total_gzip_bytes"] = total
    index_path.write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
